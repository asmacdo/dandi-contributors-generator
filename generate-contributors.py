#!/usr/bin/env python3
import json
import subprocess
import tempfile
import os
import shutil
from pathlib import Path
from typing import Dict, List, Set

def clone_repo(repo_url: str, temp_dir: str) -> str:
    """Clone a repository to a temporary directory."""
    repo_name = repo_url.split('/')[-1].replace('.git', '')
    repo_path = os.path.join(temp_dir, repo_name)

    print(f"Cloning {repo_url}...")
    subprocess.run(['git', 'clone', repo_url, repo_path],
                   check=True, capture_output=True, text=True)
    return repo_path

def get_contributors_from_repo(repo_path: str) -> List[Dict]:
    """Extract contributors from a repository using git log (commits only)."""
    original_dir = os.getcwd()
    os.chdir(repo_path)

    # Get unique contributors from git log
    result = subprocess.run(
        ['git', 'log', '--format=%aN|%aE', '--all'],
        capture_output=True, text=True, check=True
    )

    os.chdir(original_dir)

    contributors = {}
    for line in result.stdout.strip().split('\n'):
        if '|' in line:
            name, email = line.split('|', 1)
            # Use email as unique key (primary deduplication)
            if email not in contributors:
                contributors[email] = {
                    'name': name,
                    'email': email,
                    'commits': 1
                }
            else:
                contributors[email]['commits'] += 1

    return list(contributors.values())

def load_skiplist(path: str = "skiplist.txt") -> Set[str]:
    """Load a set of emails to exclude (exact match). Missing file -> empty set."""
    skiplist_file = Path(path)
    if not skiplist_file.exists():
        return set()
    with open(skiplist_file, 'r') as f:
        return {line.strip() for line in f
                if line.strip() and not line.startswith('#')}


def load_aliases(path: str = "aliases.json") -> Dict[str, List[str]]:
    """Load name->emails aliases. Missing file -> empty dict.

    Each key is a canonical (real) display name; the value lists every email
    that belongs to that person.
    """
    aliases_file = Path(path)
    if not aliases_file.exists():
        return {}
    with open(aliases_file, 'r') as f:
        return json.load(f)


def apply_aliases(contributors: List[Dict],
                  aliases: Dict[str, List[str]]) -> List[Dict]:
    """Merge a person's multiple emails into one entry and override their name.

    Contributors whose email is listed under a canonical name are merged
    together, summing commits, and their displayed name is replaced with that
    canonical name. The first email listed for the person is kept as the
    representative email.
    """
    email_to_name = {email: name
                     for name, emails in aliases.items()
                     for email in emails}

    merged: Dict[str, Dict] = {}
    for c in contributors:
        canonical = email_to_name.get(c['email'])
        if canonical is not None:
            key = canonical
            name = canonical
            email = aliases[canonical][0]
        else:
            key = c['email']
            name = c['name']
            email = c['email']

        if key in merged:
            merged[key]['commits'] += c['commits']
        else:
            merged[key] = {'name': name, 'email': email, 'commits': c['commits']}

    # Merging changed commit totals, so re-sort.
    return sorted(merged.values(), key=lambda x: x['commits'], reverse=True)


def deduplicate_contributors(all_contributors: List[Dict]) -> List[Dict]:
    """Deduplicate contributors across multiple repos."""
    unique_contributors = {}

    for contributor in all_contributors:
        email = contributor['email']
        if email in unique_contributors:
            # Merge commit counts
            unique_contributors[email]['commits'] += contributor['commits']
            # Keep the most common name variant (could be improved)
            if contributor['commits'] > unique_contributors[email]['commits']:
                unique_contributors[email]['name'] = contributor['name']
        else:
            unique_contributors[email] = contributor.copy()

    # Sort by commit count
    sorted_contributors = sorted(
        unique_contributors.values(),
        key=lambda x: x['commits'],
        reverse=True
    )

    return sorted_contributors

def generate_markdown(contributors: List[Dict]) -> str:
    """Generate markdown table of contributors."""
    markdown = "# Contributors\n\n"
    markdown += "| Name | Email | Commits |\n"
    markdown += "|------|-------|--------|\n"

    for contributor in contributors:
        name = contributor['name']
        email = contributor['email']
        commits = contributor['commits']
        # Obscure email for privacy
        email_display = email.split('@')[0][:3] + "***@" + email.split('@')[1] if '@' in email else email
        markdown += f"| {name} | {email_display} | {commits} |\n"

    markdown += f"\n**Total unique contributors: {len(contributors)}**\n"
    return markdown

def main():
    # List of repositories to process
    repos = [
        # Add your repository URLs here
        # "https://github.com/owner/repo1.git",
        # "https://github.com/owner/repo2.git",
    ]

    # Read repos from file if it exists
    repos_file = Path("repos.txt")
    if repos_file.exists():
        with open(repos_file, 'r') as f:
            repos = [line.strip() for line in f if line.strip() and not line.startswith('#')]

    if not repos:
        print("No repositories specified!")
        print("Please create a 'repos.txt' file with one repository URL per line")
        print("Or edit this script to add repositories to the 'repos' list")
        return

    all_contributors = []

    with tempfile.TemporaryDirectory() as temp_dir:
        for repo_url in repos:
            try:
                repo_path = clone_repo(repo_url, temp_dir)
                contributors = get_contributors_from_repo(repo_path)
                all_contributors.extend(contributors)
                print(f"  Found {len(contributors)} contributors in {repo_url}")
            except Exception as e:
                print(f"Error processing {repo_url}: {e}")

    # Deduplicate contributors
    unique_contributors = deduplicate_contributors(all_contributors)

    # Filter out skiplisted emails (e.g. bots)
    skiplist = load_skiplist()
    if skiplist:
        before = len(unique_contributors)
        unique_contributors = [c for c in unique_contributors
                               if c['email'] not in skiplist]
        print(f"Skiplist removed {before - len(unique_contributors)} contributor(s)")

    # Merge multiple emails per person and override display names
    aliases = load_aliases()
    if aliases:
        before = len(unique_contributors)
        unique_contributors = apply_aliases(unique_contributors, aliases)
        print(f"Aliases merged {before - len(unique_contributors)} duplicate entr(ies)")

    # Generate output
    markdown = generate_markdown(unique_contributors)

    # Write to file
    output_file = "CONTRIBUTORS.md"
    with open(output_file, 'w') as f:
        f.write(markdown)

    print(f"\nGenerated {output_file} with {len(unique_contributors)} unique contributors")

    # Also save as JSON for programmatic use
    json_file = "contributors.json"
    with open(json_file, 'w') as f:
        json.dump(unique_contributors, f, indent=2, ensure_ascii=False)
    print(f"Also saved as {json_file}")

if __name__ == "__main__":
    main()