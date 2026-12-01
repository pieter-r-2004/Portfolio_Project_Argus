import json

def separate_text(input_text):
    """
    Separates the text into sentences.
    does:
        input_text in string: The text to be separated.
    Returns:
        list: A list of sentences extracted from the input text.
    """
    # Split the text into sentences using punctuation as delimiters
    sentences = []
    sentence = ''
    for char in input_text:
        sentence += char
        if char in '.!?':
            sentences.append(sentence.strip())
            sentence = ''
    
    # Add any remaining text as a sentence
    if sentence:
        sentences.append(sentence.strip())
    
    return sentences