#!/usr/bin/env python3
"""
Script to clone a GitHub repository and run cargo expand on it.

This script allows you to analyze expanded Rust code from any GitHub repository
at a specific commit without manually cloning and building the project.
"""

import argparse
import sys
from pathlib import Path
from utils import clone_repo, checkout_commit, cleanup_repo, run_cargo_expand, ensure_rust_toolchain, print_cargo_compile_info
from utils.cargo_ops import ensure_cargo_expand_installed


def main():
    parser = argparse.ArgumentParser(
        description="Clone a GitHub repo at a specific commit and run cargo expand",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Expand a binary from a repo
  python expand_github_repo.py https://github.com/user/repo main --bin my-binary
  
  # Expand the library at a specific commit
  python expand_github_repo.py https://github.com/user/repo abc123 --lib
  
  # Expand a specific package in a workspace
  python expand_github_repo.py https://github.com/user/repo v1.0.0 -p package-name --lib
  
  # Use a specific target architecture (e.g., x86_64 on Apple Silicon)
  python expand_github_repo.py https://github.com/user/repo main --lib --target x86_64-apple-darwin
  
  # Keep the repository after expanding
  python expand_github_repo.py https://github.com/user/repo main --bin app --keep
  
  # Save output to a file
  python expand_github_repo.py https://github.com/user/repo main --lib -o output.rs
        """
    )
    
    parser.add_argument(
        "repo_url",
        help="GitHub repository URL (e.g., https://github.com/user/repo)"
    )
    
    parser.add_argument(
        "commit",
        help="Commit hash, branch name, or tag to checkout"
    )
    
    # Target specification
    target_group = parser.add_mutually_exclusive_group()
    target_group.add_argument(
        "--bin",
        metavar="NAME",
        help="Expand a specific binary target"
    )
    target_group.add_argument(
        "--lib",
        action="store_true",
        help="Expand the library target"
    )
    target_group.add_argument(
        "--test",
        metavar="NAME",
        help="Expand a specific test"
    )
    
    parser.add_argument(
        "-p", "--package",
        metavar="NAME",
        help="Package name (for workspaces with multiple packages)"
    )
    
    parser.add_argument(
        "-o", "--output",
        metavar="FILE",
        help="Save output to a file instead of printing to stdout"
    )
    
    parser.add_argument(
        "--keep",
        action="store_true",
        help="Keep the cloned repository after expanding (don't clean up)"
    )
    
    parser.add_argument(
        "--target-dir",
        metavar="PATH",
        help="Specify directory to clone into (default: temporary directory)"
    )
    
    parser.add_argument(
        "--cargo-args",
        metavar="ARGS",
        help="Additional arguments to pass to cargo expand (space-separated)"
    )
    
    parser.add_argument(
        "--show-info",
        action="store_true",
        help="Show compile flags, features, and profiles from Cargo.toml then exit"
    )
    
    parser.add_argument(
        "--toolchain",
        metavar="TOOLCHAIN",
        help="Rust toolchain to use (e.g., nightly, stable, 1.74.1)"
    )
    
    parser.add_argument(
        "--target",
        metavar="TARGET",
        help="Target architecture (e.g., x86_64-apple-darwin, aarch64-apple-darwin, x86_64-unknown-linux-gnu)"
    )
    
    args = parser.parse_args()
    
    # Check if cargo-expand is installed
    if not ensure_cargo_expand_installed():
        print("\nERROR: cargo-expand must be installed to use this script.")
        return 1
    
    repo_path = None
    try:
        # Clone the repository
        target_dir = Path(args.target_dir) if args.target_dir else None
        repo_path = clone_repo(args.repo_url, target_dir)
        
        # Checkout the specific commit
        checkout_commit(repo_path, args.commit)
        
        # Ensure the correct Rust toolchain is installed
        print("\n" + "="*60)
        toolchain_ok, toolchain_version = ensure_rust_toolchain(repo_path)
        print("="*60 + "\n")
        
        if not toolchain_ok:
            print(f"✗ Failed to set up required Rust toolchain", file=sys.stderr)
            return 1
        
        # Show compile info if requested
        if args.show_info:
            print_cargo_compile_info(repo_path, args.package)
            return 0
        
        # Prepare additional cargo arguments
        additional_args = args.cargo_args.split() if args.cargo_args else None
        
        # Run cargo expand
        print("\n" + "="*60)
        result = run_cargo_expand(
            repo_path,
            package_name=args.package,
            bin_name=args.bin,
            lib=args.lib,
            test_name=args.test,
            additional_args=additional_args,
            toolchain=args.toolchain,
            target=args.target
        )
        print("="*60 + "\n")
        
        if result['success']:
            output = result['stdout']
            
            # Save to file or print to stdout
            if args.output:
                output_path = Path(args.output)
                output_path.write_text(output)
                print(f"✓ Expanded output saved to {output_path}")
            else:
                print("Expanded output:")
                print("-" * 60)
                print(output)
            
            if result['stderr']:
                print("\nWarnings/Info:", file=sys.stderr)
                print(result['stderr'], file=sys.stderr)
            
            return 0
        else:
            print(f"✗ cargo expand failed with return code {result['returncode']}", file=sys.stderr)
            if result['stderr']:
                print("\nError output:", file=sys.stderr)
                print(result['stderr'], file=sys.stderr)
            return result['returncode']
    
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        return 130
    
    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1
    
    finally:
        # Cleanup unless --keep flag is set
        if repo_path and not args.keep:
            cleanup_repo(repo_path)
        elif repo_path and args.keep:
            print(f"\nRepository kept at: {repo_path}")


if __name__ == "__main__":
    sys.exit(main())

