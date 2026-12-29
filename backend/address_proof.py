import re
import unicodedata
from io import BytesIO
from threading import Lock

import numpy as np


PROOF_LABELS = {
    'aadhaar': 'Aadhaar',
    'driving_licence': 'Driving Licence',
    'passport': 'Passport',
    'pan': 'PAN',
}
PROOF_TYPES = ('aadhaar', 'driving_licence', 'passport')
DOCUMENT_MARKERS = {
    'aadhaar': re.compile(
        r'\b(?:a[ad]{1,3}h?a{1,2}r|u\s*i\s*d\s*a\s*i|unique\s+identification\s+authority(?:\s+of\s+india)?)\b'
        r'|आधार|ఆధార్', re.I
    ),
    'driving_licence': re.compile(r'\b(?:driving\s*licen[cs]e|driver[’\'s ]*licen[cs]e|licen[cs]e to drive)\b', re.I),
    'passport': re.compile(r'\bpassport\b', re.I),
    'pan': re.compile(r'\b(?:permanent account (?:number|no)|pan card)\b', re.I),
}
MAX_PROOF_BYTES = 5 * 1024 * 1024
MAX_PAGES = 4
MAX_IMAGE_PIXELS = 16_000_000

ADDRESS_LABEL = re.compile(
    r'^(?:[^a-zA-Z0-9]*)(?:(?:residential|current|permanent|present|postal)\s+)?addre[s5]{1,2}\b\s*[:\-]?\s*(.*)$',
    re.I,
)
FIELD_LABEL = re.compile(
    r'^(?:name|date of birth|dob|gender|sex|signature|issue date|date of issue|'
    r'expiry|valid (?:up to|until)|licen[cs]e no|passport no|aadhaar no|mobile|'
    r'phone|email|government of india|unique identification authority|www\.|'
    r'help\s*[@(]|1947\b|vid\b|enrol(?:l)?ment\b|uidai\b|'
    r'(?:permanent|present|current|residential)\s+address)\b',
    re.I,
)
NUMBER_LINE = re.compile(r'^(?:\d{4}[\s-]+\d{4}[\s-]+\d{4}|\d{12}|\d{4}[\s-]+\d{4}[\s-]+[xX*]{4}|[xX*]{4}[\s-]+[xX*]{4}[\s-]+\d{4})$')

_ocr_engine = None
_ocr_lock = Lock()


class ProofError(ValueError):
    pass


def normalize_address(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    tokens = re.findall(r'[^\W_]+', value, flags=re.UNICODE)
    abbreviations = {'street': 'st', 'road': 'rd', 'avenue': 'ave', 'apartment': 'apt', 'number': 'no'}
    return ' '.join(abbreviations.get(token, token) for token in tokens)


def extract_address_fields(text):
    addresses = []
    current = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        label = ADDRESS_LABEL.match(line)
        if label:
            if current:
                addresses.append(' '.join(current))
            current = [label.group(1)] if label.group(1) else []
        elif current is not None:
            if FIELD_LABEL.match(line) or NUMBER_LINE.fullmatch(line) or len(current) >= 12:
                if current:
                    addresses.append(' '.join(current))
                current = None
            else:
                current.append(line)
    if current:
        addresses.append(' '.join(current))
    return addresses


AADHAAR_NUMBER = re.compile(r'(?<![0-9A-Za-z])(?:[0-9Xx*]{4}[ \t-]+[0-9Xx*]{4}[ \t-]+[0-9]{4}|[0-9]{12})(?![0-9A-Za-z])')
PIN_CODE = re.compile(r'(?<!\d)\d{6}(?!\d)')


def matches_document_type(text, proof_type):
    if DOCUMENT_MARKERS[proof_type].search(text):
        return True
    if proof_type != 'aadhaar':
        return False
    if any(DOCUMENT_MARKERS[kind].search(text) for kind in ('pan', 'driving_licence', 'passport')):
        return False
    # Aadhaar reverse-side layouts include the helpline and identifier.
    return bool(
        re.search(r'(?<!\d)1947(?!\d)', text)
        and AADHAAR_NUMBER.search(text)
        and any(PIN_CODE.search(address) for address in extract_address_fields(text))
    )


def normalized_proof_address(value):
    value = re.sub(r'^\s*(?:address|permanent address|residential address)\s*[:\-]\s*', '', value, flags=re.I)
    value = re.sub(r'\b(?:pin\s*code|pincode|postal\s*code)\s*[:\-]?\s*(?=\d{6}\b)', '', value, flags=re.I)
    value = re.sub(r'\b(?:d\.?\s*no\.?|door\s*(?:no\.?|number)|house\s*(?:no\.?|number))\s*[:\-]?', 'house no ', value, flags=re.I)
    return normalize_address(value)


def address_matches(candidate, expected):
    if normalized_proof_address(candidate) == normalized_proof_address(expected):
        return True
    # A delimited care-of name may precede the postal address on Aadhaar.
    without_care_of = re.sub(
        r'^\s*(?:c\s*/\s*o|care of|s\s*/\s*o|d\s*/\s*o|w\s*/\s*o)\s*[:\-]?[^,;\d]+[,;]\s*',
        '', candidate, count=1, flags=re.I,
    )
    return without_care_of != candidate and normalized_proof_address(without_care_of) == normalized_proof_address(expected)


def _address_candidates(pages):
    return [
        candidate for text in pages for candidate in extract_address_fields(text)
        if len(normalize_address(candidate).split()) >= 3
    ]


def _ocr_image(image):
    from rapidocr_onnxruntime import RapidOCR

    global _ocr_engine
    with _ocr_lock:
        if _ocr_engine is None:
            _ocr_engine = RapidOCR()
        result, _ = _ocr_engine(np.ascontiguousarray(image))
    return '\n'.join(row[1] for row in (result or []) if float(row[2]) >= 0.6)


def _read_document(data, enhanced=False):
    import pymupdf
    from PIL import Image, ImageOps

    if data.startswith(b'%PDF-'):
        with pymupdf.open(stream=data, filetype='pdf') as document:
            if document.needs_pass or not 1 <= len(document) <= MAX_PAGES:
                raise ProofError('Upload an unlocked PDF with no more than four pages.')
            for page in document:
                text = page.get_text(sort=True)
                if text.strip():
                    yield text
                if not enhanced and (
                    (extract_address_fields(text) and any(matches_document_type(text, kind) for kind in PROOF_TYPES))
                    or DOCUMENT_MARKERS['pan'].search(text)
                ):
                    continue
                scale = min(4 if enhanced else 3, (2600 if enhanced else 2000) / max(page.rect.width, page.rect.height, 1))
                pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
                pixels = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3)
                if enhanced:
                    pixels = np.asarray(ImageOps.autocontrast(Image.fromarray(pixels).convert('L')).convert('RGB'))
                yield _ocr_image(pixels[:, :, ::-1])
    else:
        with Image.open(BytesIO(data)) as image:
            if image.format not in ('JPEG', 'PNG'):
                raise ProofError('Upload a JPG, PNG or PDF document.')
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ProofError('The image is too large. Please resize it and upload again.')
            image = ImageOps.exif_transpose(image).convert('RGB')
            image.thumbnail((2400, 2400))
            if enhanced:
                image = ImageOps.autocontrast(ImageOps.grayscale(image)).convert('RGB')
                if max(image.size) < 1800:
                    factor = min(2, 1800 / max(image.size))
                    image = image.resize(tuple(round(dimension * factor) for dimension in image.size), Image.Resampling.LANCZOS)
            yield _ocr_image(np.asarray(image)[:, :, ::-1])


def _read_upload(upload, proof_type, expected_address=None):
    label = PROOF_LABELS[proof_type]
    if upload is None or not upload.filename:
        raise ProofError(f'Upload your {label} document before completing payment.')

    data = upload.stream.read(MAX_PROOF_BYTES + 1)
    if len(data) > MAX_PROOF_BYTES:
        raise ProofError(f'{label} document must be 5 MB or smaller.')
    if not (data.startswith(b'%PDF-') or data.startswith(b'\x89PNG\r\n\x1a\n') or data.startswith(b'\xff\xd8\xff')):
        raise ProofError(f'The {label} file is unreadable. Upload a valid JPG, PNG or PDF.')

    try:
        pages = list(_read_document(data))
        first_text = '\n'.join(pages)
        if not matches_document_type(first_text, proof_type) or (
            expected_address is not None and not any(address_matches(candidate, expected_address) for candidate in _address_candidates(pages))
        ):
            try:
                pages.extend(_read_document(data, enhanced=True))
            except (ProofError, ImportError):
                raise
            except Exception:
                # Preserve the first OCR result if optional enhancement fails.
                pass
    except ProofError:
        raise
    except ImportError:
        raise
    except Exception:
        raise ProofError(f'The {label} image or document is unreadable. Upload a clear image or unlocked PDF.') from None

    text = '\n'.join(pages)
    if len(normalize_address(text).split()) < 3:
        raise ProofError(f'The {label} image is unreadable. Upload a clear image with visible text.')
    if not matches_document_type(text, proof_type):
        if proof_type == 'aadhaar' and _address_candidates(pages) and not any(
            matches_document_type(text, kind) for kind in PROOF_LABELS if kind != proof_type
        ):
            raise ProofError('The Aadhaar document could not be recognized clearly. Upload the complete address side with the UIDAI heading or helpline visible.')
        raise ProofError(f'The {label} details are incorrect. Upload the correct {label} document.')
    return pages


def verify_pan(upload):
    _read_upload(upload, 'pan')


def verify_address_proof(upload, proof_type, shipping_address):
    if proof_type not in PROOF_TYPES:
        raise ProofError('Choose Aadhaar, Driving Licence or Passport as your address proof.')
    if not isinstance(shipping_address, str) or len(normalize_address(shipping_address).split()) < 3:
        raise ProofError('Enter the full shipping address as printed on your document.')

    pages = _read_upload(upload, proof_type, shipping_address)
    candidates = _address_candidates(pages)
    if any(address_matches(candidate, shipping_address) for candidate in candidates):
        return {'type': proof_type, 'status': 'matched'}

    if candidates:
        raise ProofError('Address mismatch. The document address does not match your shipping address.')
    label = PROOF_LABELS[proof_type]
    raise ProofError(f'The {label} address is unreadable or missing. Upload a clear image of the side showing the full address.')
