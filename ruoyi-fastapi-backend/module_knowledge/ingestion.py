"""Bounded local text extraction. Never executes macros, links or document text."""
from __future__ import annotations

from io import BytesIO
from pathlib import PurePosixPath
import re
from xml.etree import ElementTree
import zipfile

from module_knowledge.service import KnowledgeError, MAX_CHUNKS, MAX_TEXT_CHARS

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_ZIP_EXPANDED_BYTES = 50 * 1024 * 1024
MAX_XML_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 500


def _checked(sections):
    if len(sections) > MAX_CHUNKS:
        raise KnowledgeError(413, '文档段落超过2000段，请拆分后上传')
    if sum(len(section['text']) for section in sections) > MAX_TEXT_CHARS:
        raise KnowledgeError(413, '文档正文超过50万字，请拆分后上传')
    cleaned = [{'location': section['location'], 'text': section['text'].strip()} for section in sections if section['text'].strip()]
    if not cleaned:
        raise KnowledgeError(400, '文件中没有可提取正文；扫描件请先OCR并核对识别结果')
    return cleaned


def _plain(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError as exc:
        raise KnowledgeError(400, '文本文件须使用UTF-8编码，请转换后上传') from exc
    if '\x00' in text:
        raise KnowledgeError(400, '文本包含二进制内容，请上传UTF-8纯文本')
    if len(text) > MAX_TEXT_CHARS:
        raise KnowledgeError(413, '文档正文超过50万字，请拆分后上传')
    sections, lines, start = [], [], 1
    for number, line in enumerate(text.splitlines(), 1):
        if line.strip():
            if not lines:
                start = number
            lines.append(line)
        elif lines:
            sections.append({'location': f'第{start}至{number-1}行', 'text': '\n'.join(lines)})
            lines = []
            if len(sections) > MAX_CHUNKS:
                raise KnowledgeError(413, '文档段落过多，请拆分后上传')
    if lines:
        sections.append({'location': f'第{start}至{start+len(lines)-1}行', 'text': '\n'.join(lines)})
    return _checked(sections)


def _docx(content):
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(entry.file_size for entry in entries) > MAX_ZIP_EXPANDED_BYTES:
                raise KnowledgeError(413, 'Word文档展开体积过大，请拆分后上传')
            if any(entry.flag_bits & 1 for entry in entries):
                raise KnowledgeError(400, '不支持加密的Word文档')
            if any(entry.file_size > MAX_XML_BYTES or (entry.file_size > 1024*1024 and entry.file_size > max(1,entry.compress_size)*300) for entry in entries):
                raise KnowledgeError(413, 'Word文档包含过大的压缩项目，请重新导出')
            names = [entry.filename for entry in entries]
            if names.count('word/document.xml') != 1 or '[Content_Types].xml' not in names:
                raise KnowledgeError(400, '不是有效的DOCX文档')
            raw_xml = archive.read('word/document.xml')
        # Parse only the main text part, without traversing relationships or links.
        try:
            xml = raw_xml.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise KnowledgeError(400, 'Word正文编码无效，请重新另存为DOCX') from exc
        if '\x00' in xml or re.search(r'<!\s*(DOCTYPE|ENTITY)\b', xml, re.IGNORECASE):
            raise KnowledgeError(400, 'Word文档包含不支持的XML声明，请重新导出')
        root = ElementTree.fromstring(xml)
        namespace = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        if root.tag != namespace + 'document':
            raise KnowledgeError(400, 'Word正文结构无效')
        sections, total = [], 0
        paragraph_number, table_number = 0, 0

        def paragraph_text(paragraph):
            fragments = []
            for node in paragraph.iter():
                if node.tag == namespace+'t':
                    fragments.append(node.text or '')
                elif node.tag == namespace+'tab':
                    fragments.append('\t')
                elif node.tag in (namespace+'br', namespace+'cr'):
                    fragments.append('\n')
            return ''.join(fragments).strip()

        def append_section(location, text):
            nonlocal total
            if not text.strip():
                return
            # Context duplicated into table rows counts toward the same budget.
            total += len(text)
            if total > MAX_TEXT_CHARS or len(sections) >= MAX_CHUNKS:
                raise KnowledgeError(413, 'Word正文及表格上下文过长，请拆分后上传')
            sections.append({'location': location, 'text': text})

        def row_cells(row):
            return [' / '.join(filter(None, (paragraph_text(p) for p in cell.iter(namespace+'p'))))
                    for cell in row.findall(namespace+'tc')]

        def format_cells(values):
            return ' | '.join(f'单元格{number}：{value or "（空白）"}' for number, value in enumerate(values, 1))

        def append_table(table):
            nonlocal table_number
            table_number += 1
            rows = table.findall(namespace+'tr')
            if not rows:
                return
            first_cells = row_cells(rows[0])
            first_context = format_cells(first_cells) if any(first_cells) else '（首行无可提取文字）'
            complex_table = any(node.tag in (namespace+'vMerge', namespace+'hMerge', namespace+'gridBefore', namespace+'gridAfter')
                                or (node.tag == namespace+'gridSpan' and node.get(namespace+'val') != '1')
                                for node in table.iter())
            complex_table = complex_table or sum(1 for _ in table.iter(namespace+'tbl')) > 1
            review_note = '\n表格含合并、省略或嵌套单元格，请核对原文位置关系。' if complex_table else ''
            for number, row in enumerate(rows, 1):
                values = row_cells(row)
                if not any(values):
                    continue
                # The first physical row is carried literally, never inferred to
                # be a header. Column/cell order remains visible to the reviewer.
                text = f'表首行（供核对）：{first_context}'
                if number != 1:
                    text += f'\n本行：{format_cells(values)}'
                text += '\n首行仅作原文位置参照，不自动判定为表头。' + review_note
                append_section(f'第{table_number}表第{number}行', text)

        def visit_blocks(parent):
            nonlocal paragraph_number
            for child in parent:
                if child.tag == namespace+'tbl':
                    append_table(child)
                elif child.tag == namespace+'p':
                    paragraph_number += 1
                    append_section(f'第{paragraph_number}段（表外）', paragraph_text(child))
                else:
                    # Also supports ordinary paragraphs/tables inside Word's
                    # content-control wrappers, without following relationships.
                    visit_blocks(child)

        body = root.find(namespace+'body')
        if body is None:
            raise KnowledgeError(400, 'Word正文结构无效')
        visit_blocks(body)
        return _checked(sections)
    except KnowledgeError:
        raise
    except (zipfile.BadZipFile, KeyError, RuntimeError, ElementTree.ParseError, ValueError, OSError) as exc:
        raise KnowledgeError(400, '无法解析DOCX，请确认文件未损坏且未加密') from exc


def _pdf(content):
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise KnowledgeError(503, '尚未安装项目的pypdfium2依赖；请安装后上传PDF，或先转为TXT/DOCX') from exc
    document = None
    try:
        document = pdfium.PdfDocument(content)
        if len(document) > MAX_PDF_PAGES:
            raise KnowledgeError(413, 'PDF超过500页，请拆分后上传')
        sections, total = [], 0
        for index in range(len(document)):
            page = document[index]
            textpage = None
            try:
                textpage = page.get_textpage()
                char_count = textpage.count_chars()
                if char_count < 0:
                    raise KnowledgeError(400, 'PDF文字数量无效，请重新导出')
                if char_count > MAX_TEXT_CHARS - total:
                    raise KnowledgeError(413, 'PDF正文超过50万字，请拆分后上传')
                # Check the native count before allocating a Python text result.
                # PDFium parsing itself is not a separately isolated process.
                text = textpage.get_text_range(count=char_count).strip() if char_count else ''
            finally:
                if textpage is not None:
                    textpage.close()
                page.close()
            if text:
                total += len(text)
                if total > MAX_TEXT_CHARS:
                    raise KnowledgeError(413, 'PDF正文超过50万字，请拆分后上传')
                sections.append({'location': f'第{index+1}页', 'text': text})
        return _checked(sections)
    except KnowledgeError:
        raise
    except Exception as exc:
        raise KnowledgeError(400, '无法解析PDF，请确认文件未损坏且未加密；扫描件需先OCR') from exc
    finally:
        if document is not None:
            document.close()


def extract_sections(filename, content):
    if not isinstance(filename, str) or not filename.strip() or len(filename) > 255:
        raise KnowledgeError(400, '文件名无效')
    if not isinstance(content, bytes) or not content:
        raise KnowledgeError(400, '上传文件不能为空')
    if len(content) > MAX_UPLOAD_BYTES:
        raise KnowledgeError(413, '单个文件不能超过10MiB')
    suffix = PurePosixPath(filename.replace('\\', '/')).suffix.lower()
    if suffix in ('.txt', '.md'):
        return _plain(content)
    if suffix == '.docx':
        return _docx(content)
    if suffix == '.pdf':
        return _pdf(content)
    raise KnowledgeError(400, '仅支持UTF-8 TXT、Markdown、DOCX和文字版PDF；旧版DOC请先转换')
