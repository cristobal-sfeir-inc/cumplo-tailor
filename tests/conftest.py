import os

# NOTE: Must be set before the application is imported
os.environ.setdefault("IS_TESTING", "1")
os.environ.setdefault("CUMPLO_BASE_URL", "https://example.com/simulador")
