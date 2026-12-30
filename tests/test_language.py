import unicodedata

import pytest

from kakapo.language import detect, resolve

GERMAN = [
    "Ich weiß nicht, was das ist.",
    "Als Gregor Samsa eines Morgens aus unruhigen Träumen erwachte, fand er sich in seinem Bett zu einem "
    "ungeheueren Ungeziefer verwandelt.",
    "Der Zug kommt heute nicht.",
    "Ich bin müde.",
    "Wir sehen uns dann am Bahnhof, oder?",
    "DAS IST NICHT GUT, UND DU WEISST ES.",
    unicodedata.normalize("NFD", "Die Tür fällt ins Schloss, und es ist still."),
]

MIXED_GERMAN = [
    "Frau Smith und Mr. Baker sind nicht mit dem Taxi nach London gefahren.",
    "Er sagte nur „see you later“ und ging dann nach Hause.",
]

NOT_GERMAN = [
    "The train does not stop here, and you have to walk.",
    "We saw the die roll as the man went to war.",
    "Die, man! War was all he had.",
    'He muttered "ich weiß nicht" and left the room without another word.',
    "Mr. Müller and Zoë met Björk at the café.",
    "Von Müller arrived.",
    "He lived on Goethestraße.",
    "Ik weet niet of het een goed idee is, maar de man was in de war.",
    "Die man is in de winter met zijn hand in het water.",
    "Jag vet inte om det är för sent att gå över ån.",
    "Der er ikke noget galt med mit hus, og det ved du.",
    "Bugün hava çok güzel, göl kenarında yürüdük.",
    "Tänään on kylmä sää, lähdetään sisään.",
    "Ő egy gyönyörű városban született, és ott él.",
    "Ja.",
    "Natürlich!",
    "Gregor Samsa",
    "Hans und Franz Müller arrived.",
    "Jürgen Groß left.",
    "Günter und Jörg left early.",
    "Der var en mand, der hed Hans.",
    "Det er mit hus, der brænder.",
    "Het volk kent noch den Gouverneur-generaal, noch de Raden van Indie, noch, de Direkteuren te Batavia.",
    "Wéi geet et dir? Mir geet et gutt, merci.",
    "他说 ich bin nicht da。",
    "12, 13, 14.",
    "",
    None,
]


@pytest.mark.parametrize("text", GERMAN + MIXED_GERMAN)
def test_clear_german_is_detected(text):
    assert detect(text) == "de" and resolve(text) == "de"


@pytest.mark.parametrize("text", NOT_GERMAN)
def test_other_and_unclear_text_is_not_detected(text):
    assert detect(text) is None


def test_undetected_text_keeps_the_script_default():
    assert resolve("The train is late.") == "en"
    assert resolve("今天天气不错。") == "zh"
    assert resolve("42", default="und") == "und"


def test_an_explicit_tag_wins_over_detection():
    text = "Ich weiß nicht, was das ist."
    assert resolve(text, "en") == "en"
    assert resolve(text, None, "nl-NL") == "nl"
    assert resolve(text, "und") == "de"


def test_a_whole_chapter_is_judged_by_its_main_language():
    german = "Er stand am Fenster und sah auf die Straße. Es war ein trüber Tag, und der Regen wollte nicht aufhören. " * 200
    english = "He stood at the window and looked at the street. It was a dull day and the rain did not stop. " * 200
    quote = "„Ich weiß nicht, ob das gut ist“, "
    assert detect(german + "“The end is near,” he said.") == "de"
    assert detect(english + quote) is None
