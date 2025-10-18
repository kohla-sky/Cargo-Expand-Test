"""
Cargo operations for running cargo expand.
"""

import subprocess
import re
import toml
import glob
from pathlib import Path
from typing import Optional, Dict, Tuple, List


def run_cargo_expand(
    repo_path: Path,
    package_name: Optional[str] = None,
    bin_name: Optional[str] = None,
    lib: bool = False,
    test_name: Optional[str] = None,
    additional_args: Optional[list] = None,
    toolchain: Optional[str] = None,
    target: Optional[str] = None
) -> Dict[str, any]:
    """
    Run cargo expand on a Rust project.
    
    Args:
        repo_path: Path to the Rust project directory
        package_name: Package name to expand (for workspaces with multiple packages)
        bin_name: Specific binary target to expand
        lib: Expand the library target
        test_name: Specific test to expand
        additional_args: Additional arguments to pass to cargo expand
        toolchain: Rust toolchain to use (e.g., "nightly", "1.74.1")
        target: Target architecture (e.g., "x86_64-apple-darwin", "aarch64-apple-darwin")
    
    Returns:
        Dictionary with 'success', 'stdout', 'stderr', and 'returncode'
        
    Example:
        result = run_cargo_expand(Path("/path/to/repo"), bin_name="my-bin")
        if result['success']:
            print(result['stdout'])
    """
    if toolchain:
        cmd = ["cargo", f"+{toolchain}", "expand"]
    else:
        cmd = ["cargo", "expand"]
    
    # Add package specification if provided
    if package_name:
        cmd.extend(["-p", package_name])
    
    # Add target specification if provided
    if target:
        cmd.extend(["--target", target])
    
    # Add target specification
    if bin_name:
        cmd.extend(["--bin", bin_name])
    elif lib:
        cmd.append("--lib")
    elif test_name:
        cmd.extend(["--test", test_name])
    
    # Add any additional arguments
    if additional_args:
        cmd.extend(additional_args)
    
    print(f"Running command: {' '.join(cmd)}")
    print(f"Working directory: {repo_path}")
    
    try:
        result = subprocess.run(
            cmd,
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=300  # 5 minute timeout
        )
        
        return {
            'success': result.returncode == 0,
            'stdout': result.stdout,
            'stderr': result.stderr,
            'returncode': result.returncode
        }
    except subprocess.TimeoutExpired:
        return {
            'success': False,
            'stdout': '',
            'stderr': 'Command timed out after 5 minutes',
            'returncode': -1
        }
    except FileNotFoundError:
        return {
            'success': False,
            'stdout': '',
            'stderr': 'cargo command not found. Make sure Rust and cargo-expand are installed.',
            'returncode': -1
        }


def get_rust_toolchain(repo_path: Path) -> Optional[str]:
    """
    Read rust-toolchain.toml or rust-toolchain file to get the required Rust version.
    
    Args:
        repo_path: Path to the repository
        
    Returns:
        The toolchain version string (e.g., "1.74.1") or None if not specified
    """
    # Check for rust-toolchain.toml
    toolchain_toml = repo_path / "rust-toolchain.toml"
    if toolchain_toml.exists():
        content = toolchain_toml.read_text()
        # Parse TOML for channel = "version"
        match = re.search(r'channel\s*=\s*["\']([^"\']+)["\']', content)
        if match:
            return match.group(1)
    
    # Check for rust-toolchain (plain text file)
    toolchain_file = repo_path / "rust-toolchain"
    if toolchain_file.exists():
        return toolchain_file.read_text().strip()
    
    return None


def ensure_rust_toolchain(repo_path: Path) -> Tuple[bool, Optional[str]]:
    """
    Check if the required Rust toolchain is available and install it if needed.
    
    Args:
        repo_path: Path to the repository
        
    Returns:
        Tuple of (success: bool, toolchain_version: Optional[str])
    """
    required_version = get_rust_toolchain(repo_path)
    
    if not required_version:
        print("No rust-toolchain file found, using default Rust version")
        return True, None
    
    print(f"Project requires Rust toolchain: {required_version}")
    
    # Check if the toolchain is installed
    try:
        result = subprocess.run(
            ["rustup", "toolchain", "list"],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0:
            installed_toolchains = result.stdout
            # Check if the required version is installed
            if required_version in installed_toolchains:
                print(f"✓ Rust {required_version} is already installed")
                return True, required_version
            else:
                print(f"Installing Rust {required_version}...")
                install_result = subprocess.run(
                    ["rustup", "install", required_version],
                    capture_output=True,
                    text=True,
                    timeout=300  # 5 minutes for installation
                )
                
                if install_result.returncode == 0:
                    print(f"✓ Successfully installed Rust {required_version}")
                    return True, required_version
                else:
                    print(f"✗ Failed to install Rust {required_version}")
                    print(install_result.stderr)
                    return False, required_version
        else:
            print("Warning: Could not check installed Rust toolchains")
            return True, required_version
            
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        print(f"Warning: rustup not available or timed out: {e}")
        print("The project may require a specific Rust version, but we'll try anyway")
        return True, required_version


def get_cargo_compile_info(cargo_toml_path: Path) -> Dict:
    """
    Extract compile flags, features, and profiles from Cargo.toml.
    
    Args:
        cargo_toml_path: Path to Cargo.toml file
        
    Returns:
        Dictionary with features, profiles, dependencies, etc.
    """
    if not cargo_toml_path.exists():
        return {"error": "Cargo.toml not found"}
    
    try:
        with open(cargo_toml_path, 'r') as f:
            cargo_data = toml.load(f)
        
        info = {}
        
        # Extract features
        if 'features' in cargo_data:
            info['features'] = cargo_data['features']
        
        # Extract profiles (release, dev, etc.)
        if 'profile' in cargo_data:
            info['profiles'] = cargo_data['profile']
        
        # Extract package info
        if 'package' in cargo_data:
            info['package'] = {
                'name': cargo_data['package'].get('name'),
                'version': cargo_data['package'].get('version'),
                'edition': cargo_data['package'].get('edition'),
            }
        
        # Extract lib/bin info
        if 'lib' in cargo_data:
            info['lib'] = cargo_data['lib']
        
        if 'bin' in cargo_data:
            info['bin'] = cargo_data['bin']
        
        # Extract dependencies (just names)
        if 'dependencies' in cargo_data:
            info['dependencies'] = list(cargo_data['dependencies'].keys())
        
        return info
    
    except Exception as e:
        return {"error": str(e)}


def print_cargo_compile_info(repo_path: Path, package_name: Optional[str] = None):
    """
    Print compile flags and features from Cargo.toml.
    
    Args:
        repo_path: Path to repository
        package_name: Package name (for workspaces)
    """
    # Find the Cargo.toml
    cargo_toml = repo_path / "Cargo.toml"
    found_package_toml = False
    
    if package_name:
        # First, try to search by reading workspace members
        if cargo_toml.exists():
            try:
                with open(cargo_toml, 'r') as f:
                    workspace_data = toml.load(f)
                if 'workspace' in workspace_data and 'members' in workspace_data['workspace']:
                    for member_pattern in workspace_data['workspace']['members']:
                        # Expand glob patterns
                        member_paths = glob.glob(str(repo_path / member_pattern / "Cargo.toml"))
                        for member_toml_str in member_paths:
                            member_toml = Path(member_toml_str)
                            if member_toml.exists():
                                # Check if this is the right package
                                with open(member_toml, 'r') as f:
                                    pkg_data = toml.load(f)
                                if pkg_data.get('package', {}).get('name') == package_name:
                                    cargo_toml = member_toml
                                    found_package_toml = True
                                    print(f"Found package '{package_name}' at: {member_toml.relative_to(repo_path)}")
                                    break
                        if found_package_toml:
                            break
            except Exception as e:
                print(f"Note: Error reading workspace: {e}")
        
        # If not found, try common workspace locations
        if not found_package_toml:
            possible_paths = [
                repo_path / "programs" / package_name.replace('_', '-') / "Cargo.toml",
                repo_path / "programs" / package_name / "Cargo.toml",
                repo_path / package_name.replace('_', '-') / "Cargo.toml",
                repo_path / package_name / "Cargo.toml",
            ]
            
            for path in possible_paths:
                if path.exists():
                    cargo_toml = path
                    found_package_toml = True
                    print(f"Found package at: {path}")
                    break
    
    info = get_cargo_compile_info(cargo_toml)
    
    if 'error' in info:
        print(f"Error reading Cargo.toml: {info['error']}")
        return
    
    print("\n" + "="*60)
    print("CARGO COMPILE INFORMATION")
    print("="*60)
    
    if 'package' in info:
        print(f"\n📦 Package: {info['package'].get('name')} v{info['package'].get('version')}")
        print(f"   Edition: {info['package'].get('edition')}")
    
    if 'lib' in info:
        print(f"\n📚 Library:")
        print(f"   Name: {info['lib'].get('name')}")
        print(f"   Crate types: {info['lib'].get('crate-type')}")
    
    if 'features' in info:
        print(f"\n🎛️  Available Features:")
        for feature, deps in info['features'].items():
            if deps:
                print(f"   • {feature}: {deps}")
            else:
                print(f"   • {feature}")
    
    if 'profiles' in info:
        print(f"\n⚙️  Build Profiles:")
        for profile_name, settings in info['profiles'].items():
            print(f"   [{profile_name}]")
            for key, value in settings.items():
                print(f"      {key} = {value}")
    
    if 'dependencies' in info:
        print(f"\n📚 Dependencies ({len(info['dependencies'])}):")
        for dep in sorted(info['dependencies'])[:10]:  # Show first 10
            print(f"   • {dep}")
        if len(info['dependencies']) > 10:
            print(f"   ... and {len(info['dependencies']) - 10} more")
    
    print("\n" + "="*60)
    print("\n💡 Tip: Use --features <name> or --no-default-features with cargo expand")
    print("   Example: --features serde,staging")
    print("="*60 + "\n")


def ensure_cargo_expand_installed() -> bool:
    """
    Check if cargo-expand is installed, and provide installation instructions if not.
    
    Returns:
        True if cargo-expand is installed, False otherwise
    """
    try:
        result = subprocess.run(
            ["cargo", "expand", "--version"],
            capture_output=True,
            text=True,
            timeout=5
        )
        if result.returncode == 0:
            print(f"cargo-expand is installed: {result.stdout.strip()}")
            return True
    except (subprocess.TimeoutExpired, FileNotFoundError):
        pass
    
    print("cargo-expand is not installed.")
    print("Install it with: cargo install cargo-expand")
    return False

