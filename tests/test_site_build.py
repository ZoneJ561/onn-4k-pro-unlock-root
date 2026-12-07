"""Check repository links and site metadata before Pages publication."""
from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_site', ROOT / 'tools/build-site.py')
site = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site)


class PageLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            self.ids.append(attrs['id'])
        for attribute in ('href', 'src'):
            if attribute in attrs:
                self.links.append(attrs[attribute])


class SiteBuildTests(unittest.TestCase):
    def test_fork_links_assets_metadata_and_navigation(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'site'
            site.build('example/project', 'https://example.github.io/project', output)
            html = (output / 'index.html').read_text()
            self.assertNotIn('@@', html)
            self.assertIn('git clone https://github.com/example/project.git', html)
            self.assertIn('https://example.github.io/project/assets/social-card.png', html)
            self.assertIn('https://github.com/example/project/blob/main/docs/WIRELESS_DEBUGGING.md', html)
            page = PageLinks()
            page.feed(html)
            self.assertEqual(len(page.ids), len(set(page.ids)))
            for link in page.links:
                if link.startswith('#'):
                    self.assertIn(link[1:], page.ids)
                elif not link.startswith(('https://', 'http://')):
                    self.assertTrue((output / link).is_file(), link)
            start = html.index('<script type="application/ld+json">') + len('<script type="application/ld+json">')
            metadata = json.loads(html[start:html.index('</script>', start)])
            self.assertEqual(metadata['mainEntityOfPage'], 'https://example.github.io/project/')
            sitemap = ET.parse(output / 'sitemap.xml')
            self.assertEqual(sitemap.find('.//{*}loc').text, 'https://example.github.io/project/')

    def test_build_refuses_to_replace_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileExistsError):
                site.build('example/project', 'https://example.github.io/project/', Path(directory))

    def test_source_directory_is_protected(self):
        with self.assertRaises(ValueError):
            site.build('example/project', 'https://example.github.io/project/', ROOT / 'site' / 'output')

    def test_invalid_repository_and_site_urls_are_rejected(self):
        for repository, url in [('bad/repo/name', 'https://example.github.io/project/'),
                                ('example/project', 'https://example.invalid/\"injected')]:
            with self.subTest(repository=repository, url=url), self.assertRaises(ValueError):
                site.build(repository, url, ROOT / 'work' / 'invalid-site')
