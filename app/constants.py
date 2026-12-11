"""Shared domain constants (no real school/student data)."""

POST_CATEGORIES = [
    "Homework",
    "Reminder / Bring",
    "Notes / Worksheet",
    "Test / Exam",
    "Daily Recap",
    "School Info",
]

SUBJECTS = [
    "General",
    "Mathematics",
    "Science",
    "Social Studies",
    "English Literature",
    "English Language",
    "Second Language",
    "Third Language",
    "Computer Science",
]

NOTEBOOK_SUBJECTS = [
    "Mathematics",
    "Science",
    "Social Studies",
    "English Literature",
    "English Language",
    "Second Language",
    "Third Language",
    "Computer Science",
]

ARTIFACT_TYPES = [
    "Class Notes",
    "Worksheet",
    "Homework Questions",
    "Other",
]

# Bag-of-Words domain keywords for deterministic subject relevance checks (no RAG)
SUBJECT_KEYWORDS: dict[str, set[str]] = {
    "Mathematics": {
        "equation", "equations", "algebra", "algebraic", "linear", "variable", "solve",
        "fraction", "percentage", "ratio", "proportion", "exponent", "exponents", "power",
        "powers", "cube", "square", "root", "roots", "geometry", "triangle", "quadrilateral",
        "angle", "angles", "polygon", "perimeter", "area", "volume", "graph", "histogram",
        "probability", "mean", "median", "mode", "polynomial", "factor", "factorization",
        "theorem", "formula", "formulas", "multiply", "divide", "sum", "integer", "rational",
        "transposition", "coefficient", "expression", "mensuration", "trigonometry", "matrix",
    },
    "Science": {
        "force", "pressure", "friction", "gravity", "mass", "weight", "density", "newton",
        "pascal", "energy", "heat", "combustion", "flame", "fuel", "calorific", "light",
        "reflection", "refraction", "lens", "mirror", "sound", "frequency", "amplitude",
        "electric", "electricity", "circuit", "current", "chemical", "reaction", "acid",
        "base", "metal", "nonmetal", "atom", "molecule", "cell", "nucleus", "cytoplasm",
        "mitochondria", "microorganism", "bacteria", "photosynthesis", "ecosystem", "plant",
        "animal", "organ", "experiment", "laboratory", "observation", "apparatus", "specimen",
    },
    "Social Studies": {
        "history", "historical", "empire", "dynasty", "kingdom", "monarch", "colonial",
        "independence", "revolution", "treaty", "constitution", "parliament", "democracy",
        "election", "electoral", "franchise", "government", "judiciary", "legislature",
        "executive", "civics", "citizen", "rights", "geography", "latitude", "longitude",
        "climate", "soil", "mineral", "resource", "resources", "renewable", "agriculture",
        "river", "mountain", "plateau", "map", "atlas", "trade", "guild", "economy",
        "production", "capital", "labour", "population", "migration", "industry", "council",
    },
    "English Literature": {
        "poem", "poetry", "poet", "stanza", "rhyme", "metaphor", "simile", "alliteration",
        "personification", "imagery", "prose", "novel", "chapter", "character", "sketch",
        "protagonist", "antagonist", "narrator", "plot", "theme", "setting", "dialogue",
        "scene", "act", "play", "drama", "shakespeare", "author", "story", "moral",
        "quotation", "memorize", "extract", "literary", "device", "devices", "summary",
    },
    "English Language": {
        "grammar", "noun", "nouns", "pronoun", "pronouns", "verb", "verbs", "adverb",
        "adjective", "preposition", "conjunction", "tense", "tenses", "clause", "phrase",
        "sentence", "subject", "predicate", "agreement", "finite", "nonfinite", "participle",
        "gerund", "infinitive", "determiner", "determiners", "article", "punctuation",
        "active", "passive", "voice", "direct", "indirect", "speech", "editing", "omission",
        "essay", "letter", "formal", "informal", "diary", "email", "comprehension", "passage",
    },
    "Second Language": {
        "tamil", "hindi", "sanskrit", "french", "iyarkai", "iyal", "thirukkural", "kural",
        "kaditham", "katturai", "ilakkanam", "sloka", "vibhakti", "vibhakthi", "shabdha",
        "sarvanam", "sangya", "kavita", "vyakaran", "anuvad", "patra", "gadya", "padya",
        "meaning", "meanings", "opposite", "opposites", "synonym", "synonyms", "translation",
    },
    "Third Language": {
        "hindi", "sanskrit", "tamil", "french", "sloka", "vibhakti", "vibhakthi", "shabdha",
        "sarvanam", "sangya", "kavita", "vyakaran", "opposite", "opposites", "synonym",
        "synonyms", "meaning", "meanings", "unseen", "passage", "poem", "translation",
    },
    "Computer Science": {
        "algorithm", "flowchart", "pseudocode", "program", "programming", "python", "html",
        "css", "javascript", "tag", "tags", "form", "forms", "input", "table", "database",
        "sql", "query", "network", "internet", "protocol", "binary", "hexadecimal", "cpu",
        "memory", "ram", "storage", "software", "hardware", "operating", "loop", "variable",
        "function", "array", "boolean", "artificial", "intelligence", "machine", "learning",
        "dataset", "computational", "thinking", "debugging", "syntax", "compiler", "code",
    },
}

# Supported upload extensions (images, PDFs, MS Office, text, common docs)
ALLOWED_EXTENSIONS = {
    # Text & Markdown
    ".txt", ".md", ".csv", ".rtf", ".json", ".log",
    # Images
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp",
    # PDF
    ".pdf",
    # MS Office & OpenDocument
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".odp",
}

TEXT_PREVIEW_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".log"}
IMAGE_PREVIEW_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
OCR_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".pdf"}
