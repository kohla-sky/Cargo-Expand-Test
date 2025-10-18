#!/usr/bin/env python3
# pip install tree_sitter tree_sitter_rust
# Intraprocedural CFG + McCabe CC for Rust source using Tree-sitter.
# Improvements:
# - Correctly increments CC by +1 per top-level short-circuit op (&&/||) in if conditions by inserting
#   one decision node per split that branches to the else-path sink, increasing E-N by 1 per split.
# - Match guards now fall through to the next arm (not the final join), approximating switch/match semantics.
# - Support if_let_expression / while_let_expression as decisions.
# - Model let-else as an early-exit split (like try '?'), consistent with early-return checks.
# - Avoid duplicate fallthrough edge to function exit when body already ends at exit.

import os
import sys
import argparse
from dataclasses import dataclass, field
from typing import List, Dict, Tuple, Optional
from tree_sitter import Language, Parser
import tree_sitter_rust as tsrust

RUST_LANGUAGE = Language(tsrust.language())
parser = Parser(RUST_LANGUAGE)

@dataclass
class Block:
    id: int
    succ: List[int] = field(default_factory=list)

@dataclass
class CFG:
    blocks: Dict[int, Block] = field(default_factory=dict)
    entry: int = 0
    exit: int = 0

    def add_block(self) -> int:
        bid = len(self.blocks)
        self.blocks[bid] = Block(id=bid, succ=[])
        return bid

    def add_edge(self, a: int, b: int):
        if b not in self.blocks[a].succ:
            self.blocks[a].succ.append(b)

def node_text(src: bytes, node) -> str:
    return src[node.start_byte:node.end_byte].decode('utf8', errors='ignore')

def find_children(node, kind: str):
    return [c for c in node.children if c.type == kind]

def first_child_of_type(node, kind: str):
    for c in node.children:
        if c.type == kind:
            return c
    return None

def is_bool_op_token(src: bytes, node) -> bool:
    # For tree-sitter-rust, operator tokens appear as standalone punctuation nodes in children.
    txt = node_text(src, node).strip()
    return txt == '&&' or txt == '||'

def count_bool_ops_in_expr(src: bytes, node) -> int:
    # Count all short-circuit boolean ops in an expression subtree by scanning tokens.
    # This avoids over/undercounting nested expressions and ignores operators inside other statements.
    cnt = 0
    stack = [node]
    while stack:
        n = stack.pop()
        for c in n.children:
            if is_bool_op_token(src, c):
                cnt += 1
            stack.append(c)
    return cnt

def is_expression_like(n) -> bool:
    # Heuristic: expression nodes typically end with '_expression' or are common expr node kinds.
    return n.type.endswith('_expression') or n.type in (
        'identifier', 'call_expression', 'field_expression', 'parenthesized_expression',
        'unary_expression', 'binary_expression', 'range_expression', 'tuple_expression',
        'index_expression', 'macro_invocation', 'let_condition'
    )

class RustCFGBuilder:
    def __init__(self, src: bytes):
        self.src = src
        self.loop_stack: List[Tuple[Optional[str], int, int]] = []  # (label, header_id, exit_id)
        self.label_map: Dict[str, Tuple[int, int]] = {}            # label -> (header_id, exit_id)
        self.func_exit: int = -1                                   # per-function exit block

    def build_for_function(self, func_node) -> CFG:
        cfg = CFG()
        entry = cfg.add_block()
        exit_block = cfg.add_block()
        cfg.entry = entry
        cfg.exit = exit_block
        self.func_exit = exit_block

        block = first_child_of_type(func_node, 'block')
        end = self._lower_block(cfg, entry, block) if block is not None else entry
        # Avoid adding a self-loop to exit; only add fallthrough if end != exit.
        if end != exit_block:
            cfg.add_edge(end, exit_block)
        return cfg

    def _lower_block(self, cfg: CFG, pred: int, block_node) -> int:
        cur = pred
        for stmt in block_node.children:
            if stmt.type in (';', '{', '}', 'attribute_item', 'line_comment', 'block_comment'):
                continue
            cur = self._lower_stmt(cfg, cur, stmt)
        return cur

    def _lower_stmt(self, cfg: CFG, pred: int, node) -> int:
        t = node.type

        # Expression statements: unwrap and process the inner expression
        if t == 'expression_statement':
            for child in node.children:
                if child.type not in (';', 'ERROR'):
                    return self._lower_stmt(cfg, pred, child)
            return pred

        # Block expressions: process statements inside
        if t == 'block':
            return self._lower_block(cfg, pred, node)

        # Labeled statements
        if t == 'labeled_statement':
            lifetime = first_child_of_type(node, 'lifetime')
            label_name = node_text(self.src, lifetime) if lifetime else None
            inner = None
            for c in node.children:
                if c.type not in ('lifetime', ':'):
                    inner = c
                    break
            return self._lower_labeled(cfg, pred, inner, label_name) if inner is not None else pred

        # if / if let
        if t in ('if_expression', 'if_let_expression'):
            return self._lower_if(cfg, pred, node)

        # while / while let / for / loop
        if t in ('while_expression', 'while_let_expression', 'for_expression', 'loop_expression'):
            return self._lower_loop(cfg, pred, node, None)

        # match
        if t == 'match_expression':
            return self._lower_match(cfg, pred, node)

        # try operator (?) as early-return split
        if t == 'try_expression':
            split = cfg.add_block()
            cfg.add_edge(pred, split)
            cont = cfg.add_block()
            cfg.add_edge(split, cont)            # success
            cfg.add_edge(split, self.func_exit)  # early return
            return cont

        # let-else modeled as early-exit split
        if t == 'let_declaration' and any(c.type == 'else_clause' or c.type == 'block' and '{' in node_text(self.src, c) for c in node.children):
            # Heuristic: if a let has an else clause/block in syntax, model as divergence
            split = cfg.add_block()
            cfg.add_edge(pred, split)
            cont = cfg.add_block()
            cfg.add_edge(split, cont)  # success path continues
            # Lower else block to exit (else in let-else must diverge: return/break/continue)
            else_clause = first_child_of_type(node, 'else_clause')
            else_block = first_child_of_type(else_clause, 'block') if else_clause else None
            if else_block is not None:
                eb_end = self._lower_block(cfg, split, else_block)
                cfg.add_edge(eb_end, self.func_exit)
            else:
                cfg.add_edge(split, self.func_exit)
            return cont

        # Loop control / returns
        if t == 'break_expression':
            label = self._break_label(node)
            _, exit_id = self._resolve_loop_targets(label)
            cfg.add_edge(pred, exit_id)
            return exit_id

        if t == 'continue_expression':
            header, _ = self._resolve_loop_targets(self._break_label(node))
            cfg.add_edge(pred, header)
            return header

        if t == 'return_expression':
            cfg.add_edge(pred, self.func_exit)
            return self.func_exit

        # Default linear node
        nxt = cfg.add_block()
        cfg.add_edge(pred, nxt)
        return nxt

    def _lower_labeled(self, cfg: CFG, pred: int, inner, label: Optional[str]) -> int:
        if inner.type in ('while_expression', 'while_let_expression', 'for_expression', 'loop_expression'):
            return self._lower_loop(cfg, pred, inner, label)
        if inner.type in ('if_expression', 'if_let_expression'):
            return self._lower_if(cfg, pred, inner)
        if inner.type == 'match_expression':
            return self._lower_match(cfg, pred, inner)
        nxt = cfg.add_block()
        cfg.add_edge(pred, nxt)
        return nxt

    def _cond_node(self, node):
        # Extract condition subnode by picking the first expression-like child prior to a block/else.
        for c in node.children:
            if c.type == 'block' or c.type == 'else_clause':
                break
            if is_expression_like(c):
                return c
        return None

    def _lower_if(self, cfg: CFG, pred: int, if_node) -> int:
        # Primary decision (entry to condition)
        dec = cfg.add_block()
        cfg.add_edge(pred, dec)

        # Count short-circuit splits in the condition expression.
        cond = self._cond_node(if_node)
        splits = count_bool_ops_in_expr(self.src, cond) if cond is not None else 0

        # Prepare else-end sink early so short-circuit paths can target it.
        else_end = cfg.add_block()

        # Insert one decision node per short-circuit op: each adds +1 to (E-N), increasing CC by 1.
        cur = dec
        for _ in range(splits):
            bool_dec = cfg.add_block()
            cfg.add_edge(cur, bool_dec)   # continue evaluating more terms
            cfg.add_edge(cur, else_end)   # short-circuit to else-path sink
            cur = bool_dec

        # Then branch
        then_block = first_child_of_type(if_node, 'block')
        then_end = cfg.add_block()
        if then_block is not None:
            tb_end = self._lower_block(cfg, cur, then_block)
            cfg.add_edge(tb_end, then_end)
        else:
            cfg.add_edge(cur, then_end)

        # Else branch (else-if handled recursively)
        else_node = first_child_of_type(if_node, 'else_clause')
        if else_node is not None:
            child = first_child_of_type(else_node, 'block')
            elif_expr = first_child_of_type(else_node, 'if_expression') or first_child_of_type(else_node, 'if_let_expression')
            if child is not None:
                eb_end = self._lower_block(cfg, cur, child)
                cfg.add_edge(eb_end, else_end)
            elif elif_expr is not None:
                eb_end = self._lower_if(cfg, cur, elif_expr)
                cfg.add_edge(eb_end, else_end)
            else:
                cfg.add_edge(cur, else_end)
        else:
            cfg.add_edge(cur, else_end)

        # Join
        join = cfg.add_block()
        cfg.add_edge(then_end, join)
        cfg.add_edge(else_end, join)
        return join

    def _lower_loop(self, cfg: CFG, pred: int, loop_node, label: Optional[str]) -> int:
        header = cfg.add_block()
        cfg.add_edge(pred, header)
        exit_id = cfg.add_block()

        # Track loop for break/continue
        self.loop_stack.append((label, header, exit_id))
        if label:
            self.label_map[label] = (header, exit_id)

        # While/while let: count short-circuit ops in condition and add one decision node per op.
        if loop_node.type in ('while_expression', 'while_let_expression'):
            cond = self._cond_node(loop_node)
            splits = count_bool_ops_in_expr(self.src, cond) if cond is not None else 0
            cur = header
            for _ in range(splits):
                mini = cfg.add_block()
                cfg.add_edge(cur, mini)     # continue evaluating
                cfg.add_edge(cur, exit_id)  # short-circuit exit
                cur = mini
            body_entry = cur
        else:
            body_entry = header

        # Body and back/exit edges
        body = first_child_of_type(loop_node, 'block')
        body_end = body_entry
        if body is not None:
            body_end = self._lower_block(cfg, body_entry, body)
        cfg.add_edge(body_end, header)  # back edge
        cfg.add_edge(header, exit_id)   # exit edge

        # Untrack loop/label
        self.loop_stack.pop()
        if label and label in self.label_map:
            self.label_map.pop(label, None)
        return exit_id

    def _lower_match(self, cfg: CFG, pred: int, match_node) -> int:
        # Sequentially attempt arms; guard failure falls through to the next arm, not to the final join.
        arms = []
        for blk in find_children(match_node, 'match_block'):
            arms.extend(find_children(blk, 'match_arm'))

        join = cfg.add_block()
        if not arms:
            cfg.add_edge(pred, join)
            return join

        cur = cfg.add_block()
        cfg.add_edge(pred, cur)

        for i, arm in enumerate(arms):
            is_last = (i == len(arms) - 1)
            next_entry = join if is_last else cfg.add_block()

            # Optional guard: model short-circuit boolean splits; guard failure -> next arm entry.
            guard = first_child_of_type(arm, 'match_arm_guard')
            arm_pred = cur
            if guard is not None:
                splits = count_bool_ops_in_expr(self.src, guard)
                for _ in range(splits):
                    dec = cfg.add_block()
                    cfg.add_edge(arm_pred, dec)       # continue guard evaluation
                    cfg.add_edge(arm_pred, next_entry)  # guard fails -> next arm
                    arm_pred = dec

            # Pattern match decision except on last arm (approximates arms-1 decisions).
            if not is_last:
                pat_dec = cfg.add_block()
                cfg.add_edge(arm_pred, pat_dec)    # match -> body
                cfg.add_edge(arm_pred, next_entry) # no match -> next arm
                arm_pred = pat_dec

            block = first_child_of_type(arm, 'block')
            if block is not None:
                arm_end = self._lower_block(cfg, arm_pred, block)
                cfg.add_edge(arm_end, join)
            else:
                # Expression-only arm: create a node then join
                arm_end = cfg.add_block()
                cfg.add_edge(arm_pred, arm_end)
                cfg.add_edge(arm_end, join)

            cur = next_entry

        return join

    def _break_label(self, break_node) -> Optional[str]:
        life = first_child_of_type(break_node, 'lifetime')
        if life:
            return node_text(self.src, life)
        txt = node_text(self.src, break_node)
        if "'" in txt:
            part = txt.split("'", 1)[1].split()[0].strip()
            return "'" + part
        return None

    def _resolve_loop_targets(self, label: Optional[str]) -> Tuple[int, int]:
        if label and label in self.label_map:
            return self.label_map[label]
        if self.loop_stack:
            _, header, exit_id = self.loop_stack[-1]
            return header, exit_id
        return self.func_exit, self.func_exit

def extract_functions(tree, src: bytes):
    funcs = []
    stack = [tree.root_node]
    while stack:
        n = stack.pop()
        if n.type == 'function_item':
            funcs.append(n)
        stack.extend(n.children)
    return funcs

def cyclomatic_from_cfg(cfg: CFG) -> int:
    # McCabe M = E - N + 2 with P=1 (per function)
    E = sum(len(b.succ) for b in cfg.blocks.values())
    N = len(cfg.blocks)
    return E - N + 2

def analyze_file(path: str):
    with open(path, 'rb') as f:
        src = f.read()
    tree = parser.parse(src)
    funcs = extract_functions(tree, src)
    results = []
    builder = RustCFGBuilder(src)
    for fn in funcs:
        name_node = next((c for c in fn.children if c.type == 'identifier'), None)
        name = node_text(src, name_node) if name_node else "<anon>"
        cfg = builder.build_for_function(fn)
        cc = cyclomatic_from_cfg(cfg)
        results.append((name, cc))
    return results

def main():
    arg_parser = argparse.ArgumentParser(
        description='Analyze Rust source files for cyclomatic complexity using CFG analysis.'
    )
    arg_parser.add_argument(
        '-o', '--output',
        required=True,
        help='Output file to write results to'
    )
    arg_parser.add_argument(
        'inputs',
        nargs='+',
        help='Input Rust files or directories to analyze'
    )
    
    args = arg_parser.parse_args()
    
    totals: List[Tuple[str, int]] = []
    for p in args.inputs:
        if os.path.isdir(p):
            for root, _, files in os.walk(p):
                for file in files:
                    if file.endswith('.rs'):
                        totals.extend(analyze_file(os.path.join(root, file)))
        elif p.endswith('.rs'):
            totals.extend(analyze_file(p))
    
    # Calculate statistics
    if not totals:
        print("No functions found to analyze.")
        return
    
    total_functions = len(totals)
    complexity_values = [cc for _, cc in totals]
    min_cc = min(complexity_values)
    max_cc = max(complexity_values)
    total_cc = sum(complexity_values)
    avg_cc = total_cc / total_functions
    
    # Count complexity distribution
    cc_distribution = {}
    for _, cc in totals:
        cc_distribution[cc] = cc_distribution.get(cc, 0) + 1
    
    # Sort by complexity (descending) for the table
    sorted_results = sorted(totals, key=lambda x: x[1], reverse=True)
    
    # Write results to output file
    with open(args.output, 'w') as out_file:
        # Header with statistics
        out_file.write("=" * 80 + "\n")
        out_file.write("CYCLOMATIC COMPLEXITY ANALYSIS REPORT\n")
        out_file.write("=" * 80 + "\n\n")
        
        out_file.write("SUMMARY STATISTICS:\n")
        out_file.write("-" * 80 + "\n")
        out_file.write(f"Total Functions Analyzed:      {total_functions}\n")
        out_file.write(f"Total Cyclomatic Complexity:   {total_cc}\n")
        out_file.write(f"Average Complexity:            {avg_cc:.2f}\n")
        out_file.write(f"Minimum Complexity:            {min_cc}\n")
        out_file.write(f"Maximum Complexity:            {max_cc}\n")
        out_file.write("\n")
        
        out_file.write("COMPLEXITY DISTRIBUTION:\n")
        out_file.write("-" * 80 + "\n")
        for cc in sorted(cc_distribution.keys()):
            count = cc_distribution[cc]
            percentage = (count / total_functions) * 100
            bar = "#" * min(50, int(percentage * 2))
            out_file.write(f"CC {cc:3d}: {count:5d} functions ({percentage:5.1f}%) {bar}\n")
        out_file.write("\n")
        
        # Top 20 most complex functions
        out_file.write("TOP 20 MOST COMPLEX FUNCTIONS:\n")
        out_file.write("-" * 80 + "\n")
        out_file.write(f"{'Rank':<6} {'Complexity':<12} {'Function Name'}\n")
        out_file.write("-" * 80 + "\n")
        for i, (name, cc) in enumerate(sorted_results[:20], 1):
            out_file.write(f"{i:<6} {cc:<12} {name}\n")
        out_file.write("\n")
        
        # Full results table
        out_file.write("=" * 80 + "\n")
        out_file.write("ALL FUNCTIONS (sorted by complexity, descending):\n")
        out_file.write("=" * 80 + "\n")
        out_file.write(f"{'Complexity':<12} {'Function Name'}\n")
        out_file.write("-" * 80 + "\n")
        for name, cc in sorted_results:
            out_file.write(f"{cc:<12} {name}\n")
    
    print(f"Analysis complete. Results written to {args.output}")
    print(f"Total functions analyzed: {total_functions}")
    print(f"Total cyclomatic complexity: {total_cc}")
    print(f"Average complexity: {avg_cc:.2f}")

if __name__ == "__main__":
    main()

# Notes:
# - The boolean-split modeling for 'if' adds exactly one decision node per &&/||, so each increases CC by +1 (E-N + 2 rises by 1).
# - Match lowering uses a chain of per-arm decisions where the last arm adds no decision, approximating classical switch/match CC of arms-1.
# - let-else is treated as an early-exit split; its else must diverge in Rust, which aligns with modeling as an edge to function exit.
# - With `cargo expand`, macro-generated control flow is visible and will be included in the CFG.

