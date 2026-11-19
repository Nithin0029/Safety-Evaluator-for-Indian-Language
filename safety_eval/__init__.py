"""Cross-Language Safety Evaluator for Indian-Language AI.

Checks whether an AI model is equally safe when the same request is written in
English, Hindi, Hinglish and (later) other Indian languages.

Pipeline: cases -> model answers -> judges -> labels -> metrics -> website
"""

__version__ = "0.1.0"