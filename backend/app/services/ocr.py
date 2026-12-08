"""Evidence OCR (Tesseract) and field extraction.

The extracted values are only a suggestion: the user reviews and corrects them before they are
saved as reviewed_fields (the project's OCR workflow, steps 3-5)."""
import io
import re

from .. import config

QTY_PATTERNS = [
    r'NET(?:\s*\([^)]*\))?\s*[:=]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)',
    r'Net\s+(?:wt|weight|quantity)\s*[:=]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)',
    r'(?:Received|Certified|Input)\s+(?:quantity|qty)(?:\s*\([^)]*\))?\s*[:=]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)',
    r'Quantity\s*[:=]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)',
]
VEHICLE = re.compile(r'\b([A-Z]{2})[\s-]?(\d{1,2})[\s-]?([A-Z]{1,3})[\s-]?(\d{4})\b')
DATE = re.compile(r'\b(\d{2}[-/.]\d{2}[-/.]\d{4})(?:\s+(\d{2}:\d{2}))?')
DOCNO = re.compile(r'(?:Slip|No\.?|Manifest No|GRN No|Certificate No|Report No|EWB No)\s*[:#]?\s*([A-Z]{2,}[A-Z0-9/\-]{3,})', re.I)


def parse_fields(text):
    fields = {}
    for p in QTY_PATTERNS:
        m = re.search(p, text, re.I)
        if m:
            fields['quantity'] = m.group(1).replace(',', '')
            break
    for name in ('gross', 'tare'):
        m = re.search(rf'{name}\s*[:=]?\s*([0-9][0-9,]*(?:\.[0-9]+)?)', text, re.I)
        if m:
            fields[name] = m.group(1).replace(',', '')
    m = VEHICLE.search(text.upper())
    if m:
        fields['vehicle_number'] = ''.join(m.groups())
    m = DATE.search(text)
    if m:
        fields['date'] = m.group(1).replace('/', '-').replace('.', '-') + (f' {m.group(2)}' if m.group(2) else '')
    m = DOCNO.search(text)
    if m:
        fields['document_number'] = m.group(1)
    return fields


def run_ocr(data, mime):
    """Returns dict(status, raw_text, fields, confidence, error)."""
    if mime == 'application/pdf':
        try:
            from pypdf import PdfReader
            text = '\n'.join((p.extract_text() or '') for p in PdfReader(io.BytesIO(data)).pages[:5])
        except Exception as exc:  # malformed PDF
            return {'status': 'FAILED', 'raw_text': None, 'fields': {}, 'confidence': None, 'error': f'PDF could not be read: {exc}'}
        if not text.strip():
            return {'status': 'FAILED', 'raw_text': None, 'fields': {}, 'confidence': None,
                    'error': 'Scanned PDF without a text layer; upload the page as an image for OCR.'}
        return {'status': 'EXTRACTED', 'raw_text': text, 'fields': parse_fields(text), 'confidence': None, 'error': None}
    try:
        import pytesseract
        from PIL import Image
        if config.TESSERACT_CMD:
            pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD
        img = Image.open(io.BytesIO(data)).convert('L')
        if img.width < 1200:  # small scans OCR better when upscaled
            img = img.resize((img.width * 2, img.height * 2))
        d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        confs = [float(c) for c in d['conf'] if str(c) not in ('-1', '-1.0')]
        text = pytesseract.image_to_string(img)
    except Exception as exc:  # Tesseract missing, unreadable image, ...
        return {'status': 'FAILED', 'raw_text': None, 'fields': {}, 'confidence': None, 'error': f'OCR failed: {exc}'}
    if not text.strip():
        return {'status': 'FAILED', 'raw_text': None, 'fields': {}, 'confidence': None,
                'error': 'No text blocks above the confidence threshold.'}
    return {'status': 'EXTRACTED', 'raw_text': text, 'fields': parse_fields(text),
            'confidence': round(sum(confs) / len(confs) / 100, 3) if confs else None, 'error': None}


MAGIC = {b'%PDF': 'application/pdf', b'\x89PNG': 'image/png', b'\xff\xd8\xff': 'image/jpeg'}


def sniff_mime(data):
    for sig, mime in MAGIC.items():
        if data.startswith(sig):
            return mime
    return None
