"""
test_ai.py — Example Usage of the AI Engine

Run this script to test the natural language to structured JSON parsing.
Make sure you have loaded your API keys into the .env file!
"""

import logging
from dotenv import load_dotenv

# Load the API keys and configuration from .env
load_dotenv()

# Configure basic logging so we can see the internal process
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

from ai.command_parser import CommandParser
from ai.exceptions import AIEngineError

def test_natural_language_command():
    parser = CommandParser()
    
    # Try a complex natural language command
    user_command = "I need you to open my vscode, then open Google Chrome, and finally check my system battery status."
    
    print("\n" + "="*50)
    print(f"USER COMMAND: '{user_command}'")
    print("="*50 + "\n")
    
    try:
        # The parser will handle routing, prompting, generating, and validating
        structured_json = parser.parse_command(user_command)
        
        print("\n" + "="*50)
        print("🎉 SUCCESS! Generated Validated Payload:")
        import json
        print(json.dumps(structured_json, indent=4))
        print("="*50 + "\n")
        
    except AIEngineError as e:
        print(f"\n❌ AI Engine failed: {e}")

if __name__ == "__main__":
    test_natural_language_command()
