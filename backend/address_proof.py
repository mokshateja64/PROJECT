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
AADHAAR_ADDRESS_LABEL = re.compile(
    r'^\s*(?:[^\x00-\x7f:]+\s*[:/]?\s*)?(?:postal\s+)?addre[s5]{1,2}\s*[:：\-]\s*(.*)$',
    re.I,
)
AADHAAR_FOOTER = re.compile(
    r'(?:^|\s)(?:\b(?:help\s*@\s*uidai|www\s*\.\s*uidai|'
    r'myaadhaar\s*\.\s*uidai|unique identification authority|'
    r'aadhaar is proof|vid\s*[:：])|(?:[x*]{4}[\s-]+){2}\d{4}\b)', re.I,
)

_ocr_engine = None
_ocr_lock = Lock()


class ProofError(ValueError):
    pass


def normalize_address(value):
    value = unicodedata.normalize('NFKC', value).casefold()
    tokens = re.findall(r'[^\W_]+', value, flags=re.UNICODE)
    abbreviations = {'street': 'st', 'road': 'rd', 'avenue': 'ave', 'apartment': 'apt', 'number': 'no'}
    return ' '.join(abbreviations.get(token, token) for token in tokens)


def extract_address_fields(text, proof_type=None):
    addresses = []
    current = None
    aadhaar = proof_type == 'aadhaar'
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        label = ADDRESS_LABEL.match(line)
        if aadhaar and not label:
            label = AADHAAR_ADDRESS_LABEL.match(line)
        if label:
            if current:
                addresses.append('\n'.join(current))
            current = []
            line = label.group(1).strip()
            if not line:
                continue
        if current is not None:
            footer = AADHAAR_FOOTER.search(line) if aadhaar else None
            if footer:
                line = line[:footer.start()].strip(' ,|')
            if line and not (FIELD_LABEL.match(line) or NUMBER_LINE.fullmatch(line)) and len(current) < 12:
                current.append(line)
                if not footer:
                    continue
            if current:
                addresses.append('\n'.join(current))
            current = None
    if current:
        addresses.append('\n'.join(current))
    return addresses


AADHAAR_NUMBER = re.compile(r'(?<![0-9A-Za-z])(?:[0-9Xx*]{4}[ \t-]+[0-9Xx*]{4}[ \t-]+[0-9]{4}|[0-9]{12})(?![0-9A-Za-z])')
PIN_CODE = re.compile(r'(?<!\d)\d{6}(?!\d)')
LETTER_ENROLMENT = re.compile(r'\benrol(?:l)?ment\s*(?:no\.?|number)\b', re.I)
LETTER_ADDRESSEE = re.compile(r'^\s*to\s*[:.]?\s*$', re.I)
LETTER_RELATION = re.compile(r'^\s*[csdw]\s*/\s*[o0]\b', re.I)
LETTER_POSTCODE = re.compile(r'(?<!\d)\d{6}(?:\s*[,.-]?\s*india)?\W*$', re.I)
INDIAN_STATES = (
    'andhra pradesh', 'arunachal pradesh', 'assam', 'bihar', 'chhattisgarh', 'goa',
    'gujarat', 'haryana', 'himachal pradesh', 'jharkhand', 'karnataka', 'kerala',
    'madhya pradesh', 'maharashtra', 'manipur', 'meghalaya', 'mizoram', 'nagaland',
    'odisha', 'punjab', 'rajasthan', 'sikkim', 'tamil nadu', 'telangana', 'tripura',
    'uttar pradesh', 'uttarakhand', 'west bengal', 'andaman and nicobar islands',
    'chandigarh', 'dadra and nagar haveli and daman and diu', 'delhi',
    'jammu and kashmir', 'ladakh', 'lakshadweep', 'puducherry',
)
STATES_BY_COMPACT_NAME = {state.replace(' ', ''): state for state in INDIAN_STATES}
STATE_NAME = re.compile(
    r'\b(?:' + '|'.join(
        r' *'.join(state.split()) for state in sorted(INDIAN_STATES, key=len, reverse=True)
    ) + r')\b',
)


def one_letter_typo(first, second):
    if not first.isalpha() or not second.isalpha() or abs(len(first) - len(second)) > 1:
        return False
    short, long = sorted((first, second), key=len)
    differences = [index for index, pair in enumerate(zip(short, long)) if pair[0] != pair[1]]
    if len(short) != len(long):
        index = differences[0] if differences else len(short)
        return short == long[:index] + long[index + 1:]
    if len(differences) == 1:
        return True
    if len(differences) != 2:
        return False
    first_index, second_index = differences
    return second_index == first_index + 1 and short[first_index:second_index + 1] == long[first_index:second_index + 1][::-1]


def same_locality(printed, entered):
    printed_letters = printed.replace(' ', '')
    entered_letters = entered.replace(' ', '')
    return printed_letters == entered_letters or (
        min(len(printed_letters), len(entered_letters)) >= 4 and one_letter_typo(printed_letters, entered_letters)
    )


def aadhaar_shipping_location(address):
    parts = [normalized_aadhaar_address(part) for part in re.split(r'[,;\n]', address)]
    postal = ' '.join(parts)
    pins = set(PIN_CODE.findall(postal))
    if len(pins) != 1:
        raise ProofError('Include one six-digit PIN code in the Billing Address.')
    pin = pins.pop()
    postal_fields = re.compile(rf'\b(?:{pin}|india|state)\b')
    states = {STATES_BY_COMPACT_NAME[name.replace(' ', '')] for name in STATE_NAME.findall(postal)}
    corrected_parts = {}
    if not states:
        for part in parts:
            entered = postal_fields.sub(' ', part).replace(' ', '')
            matches = [state for name, state in STATES_BY_COMPACT_NAME.items() if one_letter_typo(entered, name)]
            if len(matches) == 1:
                corrected_parts[part] = matches[0]
                states.add(matches[0])
    if len(states) != 1:
        raise ProofError('Include one full state or union territory name in the Billing Address.')
    state = states.pop()
    localities = set()
    for part in parts:
        if part in corrected_parts:
            continue
        place = ' '.join(postal_fields.sub(' ', STATE_NAME.sub(' ', part)).split())
        place = re.sub(r'^(?:village|town|city|district)\s+', '', place)
        if any(letter.isalpha() for letter in place):
            localities.add(place)
    if not localities:
        raise ProofError('Include your village or city in the Billing Address.')
    return localities, state, pin


def aadhaar_location_matches(candidate, location):
    localities, state, pin = location
    postal = normalized_aadhaar_address(candidate)
    # OCR can run the district and state together on the line before the PIN.
    # Keep every state letter and all six PIN digits exact.
    state_letters = ' *'.join(map(re.escape, state.replace(' ', '')))
    state_pin = rf'{state_letters} {pin}\b|\b{pin} {state_letters}\b'
    state_name = rf'\b{state_letters}\b'
    if pin not in PIN_CODE.findall(postal) or not (re.search(state_name, postal) or re.search(state_pin, postal)):
        return False
    # Compare complete printed locality components, including the district
    # on letter layouts where it shares a line with the state and PIN.
    for part in re.split(r'[,;\n]', candidate):
        place = normalized_aadhaar_address(part)
        place = re.sub(rf'\b{pin}\b', '', place).strip()
        place = re.sub(state_name, '', place).strip()
        place = re.sub(rf'{state_letters}$', '', place).strip()
        place = re.sub(r'^(?:village|town|city|district)\s+', '', place)
        if any(same_locality(place, entered) for entered in localities):
            return True
        place = re.sub(r'\s+(?:rural|urban)$', '', place)
        place = re.sub(r'\s+bit\s+[ivx\d]+$', '', place)
        if any(same_locality(place, entered) for entered in localities):
            return True
    return False


def extract_aadhaar_letter_addresses(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    addresses = []
    for index, line in enumerate(lines):
        if not LETTER_ADDRESSEE.fullmatch(line) or not any(
            LETTER_ENROLMENT.search(header) for header in lines[max(0, index - 3):index]
        ):
            continue
        postal_lines = []
        started = False
        for below in lines[index + 1:index + 17]:
            if FIELD_LABEL.match(below) or NUMBER_LINE.fullmatch(below):
                break
            if not re.search(r'[A-Za-z0-9]', below):
                continue
            if not started:
                # The first English line is the recipient's name, unless the
                # address starts directly with a relationship or house number.
                started = True
                if LETTER_RELATION.match(below) or not re.search(r'\d', below):
                    continue
            elif not postal_lines and LETTER_RELATION.match(below):
                continue
            # A standalone numeric house line sometimes uses OCR letter O.
            if not postal_lines and re.fullmatch(r'[0O]{2}', below, re.I):
                below = '00'
            postal_lines.append(below)
            if LETTER_POSTCODE.search(below):
                addresses.append('\n'.join(postal_lines))
                # Some letters print the same locality twice on consecutive lines.
                deduplicated = [postal_lines[0]]
                for part in postal_lines[1:]:
                    if not re.search(r'\d', part) and normalize_address(part) == normalize_address(deduplicated[-1]):
                        continue
                    deduplicated.append(part)
                if deduplicated != postal_lines:
                    addresses.append('\n'.join(deduplicated))
                break
    return addresses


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
        and any(PIN_CODE.search(address) for address in extract_address_fields(text, proof_type))
    )


def normalized_proof_address(value):
    value = re.sub(r'^\s*(?:address|permanent address|residential address)\s*[:\-]\s*', '', value, flags=re.I)
    value = re.sub(r'\b(?:pin(?:\s*code)?|postal\s*code)\s*[:\-]?\s*(?=\d{6}\b)', '', value, flags=re.I)
    value = re.sub(r'\b(?:d\.?\s*no\.?|door\s*(?:no\.?|number)|house\s*(?:no\.?|number))\s*[:\-]?', 'house no ', value, flags=re.I)
    return normalize_address(value)


def normalized_aadhaar_address(value):
    value = unicodedata.normalize('NFKC', value)
    value = value.replace('&', ' and ')
    # Ignore standard field labels while retaining their values.
    value = re.sub(
        r'\b(?:district|dist\.?|state|sub[- ]district|village|town|city|po|post office|'
        r'taluk|tehsil|mandal|locality|street|road|area|landmark)\s*:', '', value, flags=re.I,
    )
    value = re.sub(r'\b(?:india|bharat)[\s,.]*$', '', value, flags=re.I)
    value = re.sub(r'\b(?:india|bharat)\s*[-, ]+\s*(?=\d{6}\W*$)', '', value, flags=re.I)
    normalized = normalized_proof_address(value)
    return re.sub(r'\bhouse no (?=\d)', '', normalized)


def address_matches(candidate, expected, proof_type=None):
    normalize = normalized_aadhaar_address if proof_type == 'aadhaar' else normalized_proof_address
    if normalize(candidate) == normalize(expected):
        return True
    # A delimited care-of name may precede the postal address on Aadhaar.
    without_care_of = re.sub(
        r'^\s*(?:c\s*/\s*o|care of|s\s*/\s*o|d\s*/\s*o|w\s*/\s*o)\s*[:\-]?[^,;\d\n]+[,;\n]\s*',
        '', candidate, count=1, flags=re.I,
    )
    return without_care_of != candidate and normalize(without_care_of) == normalize(expected)


def _address_candidates(pages, proof_type):
    candidates = [
        candidate for text in pages for candidate in extract_address_fields(text, proof_type)
        if len(normalize_address(candidate).split()) >= 3
    ]
    if proof_type == 'aadhaar':
        candidates.extend(
            candidate for text in pages for candidate in extract_aadhaar_letter_addresses(text)
            if len(normalize_address(candidate).split()) >= 3
        )
    return candidates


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


def _read_upload(upload, proof_type, matches_address=None):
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
            matches_address is not None and not any(map(matches_address, _address_candidates(pages, proof_type)))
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
        if proof_type == 'aadhaar' and _address_candidates(pages, proof_type) and not any(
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

    if proof_type == 'aadhaar':
        location = aadhaar_shipping_location(shipping_address)

        def matches_address(candidate):
            return aadhaar_location_matches(candidate, location)
    else:
        def matches_address(candidate):
            return address_matches(candidate, shipping_address, proof_type)

    pages = _read_upload(upload, proof_type, matches_address)
    candidates = _address_candidates(pages, proof_type)
    if any(map(matches_address, candidates)):
        return {'type': proof_type, 'status': 'matched'}

    if proof_type == 'aadhaar':
        if any(PIN_CODE.search(candidate) for candidate in candidates):
            raise ProofError('Address mismatch. Check that your village or city, state, and PIN code match your Aadhaar.')
        raise ProofError('The Aadhaar postal details could not be read. Upload a clear photo showing the village or city, state, and PIN code.')
    if candidates:
        raise ProofError('Address mismatch. The document address does not match your shipping address.')
    label = PROOF_LABELS[proof_type]
    raise ProofError(f'The {label} address is unreadable or missing. Upload a clear image of the side showing the full address.')
