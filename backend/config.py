import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# OpenAI Configuration
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-3.5-turbo")

# API Configuration
API_HOST = os.getenv("API_HOST", "127.0.0.1")
API_PORT = int(os.getenv("API_PORT", "8000"))

# Document Processing Configuration
MAX_FILE_SIZE_MB = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
POSITION_TOLERANCE = float(os.getenv("POSITION_TOLERANCE", "0.15"))

# AI Analysis Configuration
AI_BATCH_SIZE = int(os.getenv("AI_BATCH_SIZE", "5"))
AI_TEMPERATURE = float(os.getenv("AI_TEMPERATURE", "0.3"))

# Validation
if not OPENAI_API_KEY:
    raise ValueError("OPENAI_API_KEY environment variable is required")

print(f"Configuration loaded - Model: {OPENAI_MODEL}, Host: {API_HOST}:{API_PORT}")