"""Convert selected Obsidian Markdown to text for the local reader."""
import re
from html.parser import HTMLParser

from markdown_it import MarkdownIt


def wiki_link(state, silent):
    start = state.pos
    embedded = state.src.startswith('![[', start)
    opening = 3 if embedded else 2
    if not embedded and not state.src.startswith('[[', start):
        return False
    end = state.src.find(']]', start + opening, state.posMax)
    if end < 0:
        return False
    raw = state.src[start + opening:end]
    target, separator, alias = raw.partition('|')
    label = alias if separator else target.replace('#', ', ').strip(', ')
    # An image embed without an alternative label has no useful spoken text.
    if embedded and not separator and re.search(r'\.(?:png|jpe?g|gif|webp|svg|bmp|avif)$', target, re.I):
        label = ''
    if not silent and label:
        state.push('text', '', 0).content = label
    state.pos = end + 2
    return True


PARSER = MarkdownIt('commonmark').enable(['table', 'strikethrough'])
PARSER.inline.ruler.before('link', 'obsidian_wikilink', wiki_link)


class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def html_text(value):
    parser = HTMLText()
    parser.feed(value)
    parser.close()
    return ''.join(parser.parts)


def clean_obsidian_text(text):
    """Preserve prose and code contents, removing structural Markdown syntax."""
    output = []
    for token in PARSER.parse(text):
        if token.type == 'inline':
            parts = []
            for child in token.children or ():
                if child.type in ('text', 'code_inline', 'image'):
                    value = child.content
                    if child.type == 'text':
                        value = re.sub(r'==(?=\S)(.+?)(?<=\S)==', r'\1', value)
                        # A selection can start or end halfway through a
                        # formatting span, leaving an unmatched delimiter.
                        value = re.sub(r'(?<!\S)(?:\*\*|__|~~|==)(?=\S)|(?<=\S)(?:\*\*|__|~~|==)(?!\S)', '', value)
                    parts.append(value)
                elif child.type in ('softbreak', 'hardbreak'):
                    parts.append('\n')
                elif child.type == 'html_inline':
                    parts.append(html_text(child.content))
            line = ''.join(parts)
            # Checkboxes are ordinary text to CommonMark, but task markers
            # in Obsidian are formatting, not content to spell out.
            line = re.sub(r'^\s*\[![\w-]+\][+-]?\s*', '', line)
            output.append(re.sub(r'^\s*\[[ xX-]\]\s*', '', line))
        elif token.type in ('fence', 'code_block'):
            output.append(token.content)
        elif token.type == 'html_block':
            output.append(html_text(token.content))
        elif token.type in ('td_close', 'th_close'):
            output.append('  ')
        elif token.type in ('paragraph_close', 'heading_close', 'tr_close'):
            output.append('\n')
    result = ''.join(output)
    result = re.sub(r'\n[ \t]+', '\n', result)
    result = re.sub(r'\n{3,}', '\n\n', result)
    return result.strip()
