#!/usr/bin/env python3
"""Build the static website with repository-specific public links."""
import argparse
import json
from pathlib import Path
import re
import shutil


ROOT = Path(__file__).resolve().parents[1]


def build(repository, site_url, output):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository):
        raise ValueError('Use a GitHub owner/repository name')
    if not re.fullmatch(r'https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9_.-]+)*/?', site_url):
        raise ValueError('Use the HTTPS GitHub Pages site URL')
    source = ROOT / 'site'
    output = Path(output).resolve()
    if output == ROOT or output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError('Choose an output directory separate from the source tree')
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source, output, dirs_exist_ok=True)
    replacements = {'@@REPOSITORY_URL@@': 'https://github.com/' + repository,
                    '@@SITE_URL@@': site_url.rstrip('/') + '/'}
    for path in (output / 'index.html', output / 'sitemap.xml'):
        text = path.read_text()
        for old, new in replacements.items():
            text = text.replace(old, new)
        if '@@' in text:
            raise ValueError('Unresolved website template value')
        path.write_text(text)
    print(json.dumps({'output': str(output), 'built': True}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--site-url', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    build(args.repository, args.site_url, args.output)


if __name__ == '__main__':
    main()
