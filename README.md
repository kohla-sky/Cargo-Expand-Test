# Cargo Expand for GitHub Repositories

A modular Python script that clones a GitHub repository at a specific commit and runs `cargo expand` on it. This is useful for analyzing macro expansions and generated code without manually setting up the project.

## Features

- 🔄 Clone any GitHub repository
- 📌 Checkout specific commits, branches, or tags
- 🔍 Run `cargo expand` on libraries, binaries, or tests
- 📦 Support for Rust workspaces with multiple packages
- 🧹 Automatic cleanup of temporary directories
- 💾 Save expanded output to files
- 🛠️ Modular utility functions for reuse

## Prerequisites

Make sure you have the following installed:

1. **Python 3.6+**
2. **Git** - for cloning repositories
3. **Rust and Cargo** - [Install from rustup.rs](https://rustup.rs/)
4. **cargo-expand** - Install with:
   ```bash
   cargo install cargo-expand
   ```

## Installation

Clone this repository or download the files:

```bash
git clone <this-repo-url>
cd Cargo-Expand-Test
```

Make the main script executable (optional):

```bash
chmod +x expand_github_repo.py
```

## Usage

### Basic Syntax

```bash
python expand_github_repo.py <REPO_URL> <COMMIT> [OPTIONS]
```

### Examples

**1. Expand a binary from the main branch:**
```bash
python expand_github_repo.py https://github.com/user/repo main --bin my-binary
```

**2. Expand the library at a specific commit:**
```bash
python expand_github_repo.py https://github.com/user/repo abc123def --lib
```

**3. Expand a specific package in a workspace:**
```bash
python expand_github_repo.py https://github.com/rust-lang/cargo v0.70.0 -p cargo --lib
```

**4. Save output to a file:**
```bash
python expand_github_repo.py https://github.com/user/repo main --lib -o expanded_output.rs
```

**5. Keep the cloned repository for inspection:**
```bash
python expand_github_repo.py https://github.com/user/repo main --bin app --keep
```

**6. Expand a specific module or item:**
```bash
python expand_github_repo.py https://github.com/user/repo main --lib --cargo-args "module::function"
```

### Options

| Option | Description |
|--------|-------------|
| `repo_url` | GitHub repository URL (required) |
| `commit` | Commit hash, branch name, or tag (required) |
| `--bin NAME` | Expand a specific binary target |
| `--lib` | Expand the library target |
| `--test NAME` | Expand a specific test |
| `-p, --package NAME` | Package name (for workspaces) |
| `-o, --output FILE` | Save output to a file |
| `--keep` | Don't delete the cloned repository |
| `--target-dir PATH` | Specify where to clone (default: temp dir) |
| `--cargo-args ARGS` | Additional arguments for cargo expand |

## Module Structure

The project is organized into reusable modules:

```
Cargo-Expand-Test/
├── expand_github_repo.py    # Main script
├── utils/
│   ├── __init__.py          # Package initialization
│   ├── git_ops.py           # Git operations (clone, checkout, cleanup)
│   └── cargo_ops.py         # Cargo operations (expand, check installation)
├── requirements.txt         # Dependencies (none needed!)
└── README.md               # This file
```

### Using the Utils Module

You can import and use the utility functions in your own scripts:

```python
from utils import clone_repo, checkout_commit, run_cargo_expand, cleanup_repo
from pathlib import Path

# Clone a repo
repo_path = clone_repo("https://github.com/user/repo")

# Checkout a specific commit
checkout_commit(repo_path, "abc123")

# Run cargo expand
result = run_cargo_expand(repo_path, lib=True)
if result['success']:
    print(result['stdout'])

# Clean up
cleanup_repo(repo_path)
```

## How It Works

1. **Clone**: The script clones the specified GitHub repository to a temporary directory
2. **Checkout**: It checks out the specified commit, branch, or tag
3. **Expand**: It runs `cargo expand` with your specified options
4. **Output**: The expanded code is printed or saved to a file
5. **Cleanup**: The temporary directory is removed (unless `--keep` is used)

## Troubleshooting

### "cargo-expand is not installed"

Install it with:
```bash
cargo install cargo-expand
```

### "git command not found"

Install git from [git-scm.com](https://git-scm.com/)

### Compilation errors during expand

Some projects may require specific Rust versions or features. You can pass additional flags:
```bash
python expand_github_repo.py https://github.com/user/repo main --lib --cargo-args "--features full"
```

### Repository not found or access denied

Make sure:
- The repository URL is correct
- You have access to the repository (for private repos)
- Your git credentials are configured

## License

This project is provided as-is for educational and development purposes.

## Contributing

Feel free to submit issues or pull requests to improve this tool!

