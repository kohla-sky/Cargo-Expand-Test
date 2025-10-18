"""
Git operations for cloning and managing repositories.
"""

import subprocess
import shutil
import tempfile
from pathlib import Path
from typing import Optional


def clone_repo(repo_url: str, target_dir: Optional[Path] = None) -> Path:
    """
    Clone a GitHub repository to a temporary or specified directory.
    
    Args:
        repo_url: The GitHub repository URL (e.g., https://github.com/user/repo)
        target_dir: Optional target directory. If None, creates a temporary directory.
    
    Returns:
        Path to the cloned repository
        
    Raises:
        subprocess.CalledProcessError: If git clone fails
    """
    if target_dir is None:
        target_dir = Path(tempfile.mkdtemp(prefix="cargo_expand_"))
    else:
        target_dir = Path(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
    
    print(f"Cloning repository {repo_url}...")
    subprocess.run(
        ["git", "clone", repo_url, str(target_dir)],
        check=True,
        capture_output=True,
        text=True
    )
    
    print(f"Repository cloned to {target_dir}")
    return target_dir


def checkout_commit(repo_path: Path, commit: str) -> None:
    """
    Checkout a specific commit in the repository.
    
    Args:
        repo_path: Path to the git repository
        commit: Commit hash, branch name, or tag to checkout
        
    Raises:
        subprocess.CalledProcessError: If git checkout fails
    """
    print(f"Checking out commit/ref: {commit}...")
    subprocess.run(
        ["git", "checkout", commit],
        cwd=repo_path,
        check=True,
        capture_output=True,
        text=True
    )
    print(f"Checked out {commit}")


def cleanup_repo(repo_path: Path) -> None:
    """
    Remove the cloned repository directory.
    
    Args:
        repo_path: Path to the repository to remove
    """
    if repo_path.exists():
        print(f"Cleaning up repository at {repo_path}...")
        shutil.rmtree(repo_path)
        print("Cleanup complete")

