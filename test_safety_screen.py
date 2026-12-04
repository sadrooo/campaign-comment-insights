"""Regression check for the side-effect rule.

Run with:  python3 test_safety_screen.py

MUST_FLAG holds comment texts that were missed by the model alone in the first
full run. They are the reason the keyword screen exists, so they are the
contract this project must keep. MUST_NOT_FLAG holds comments that name a
symptom only to say it did not happen; they verify the negation list.

The screen only ever adds a flag, so a comment the model flags stays flagged
whatever this test says.
"""
import sys

from safety_screen import screen_text

MUST_FLAG = (
    "Krass. Von Gastrelle hatte ich tagelang Verstopfung Danke!",
    "Krass. Von Gastrelle hatte ich tagelang Verstopfung 👍 <3",
    "Hmm ich bin am nächsten Morgen total benommen",
    "I feel super groggy the whole next morning 👍",
    "Ehrlich gesagt, schlafe besser 👍 meine Oma hat es auch genommen und war am nächsten Tag total verwirrt",
    "Sleeping better 👍 my grandma took it too and she was really confused the next day",
    "Juckreiz weg ❤️ die Haut wo ich sie 6 Wochen benutzt habe sieht jetzt dünner aus, ist das normal? 🙏",
    "Sodbrennen weg 🙌 einziger Haken, war seit 3 Tagen nicht richtig auf dem Klo haha 👍",
    "Also 5 Sterne fürs Schlafen. Seitdem muss ich auch viel seltener aufs Klo, keine Ahnung ob das zusammenhängt",
    "Hilft! Kribbelt die ersten 10 Minuten ziemlich stark, dann ist es ok #empfehlung",
    "Hmm helps! Tingles a lot for the first 10 minutes but then fine #recommend",
    "Hmm great taste, works fast. Felt a bit sick afterwards but probably the pizza",
    "Krass. Guter Geschmack, wirkt schnell. Mir war danach etwas übel, war aber wohl die Pizza!",
    "Ok so this cream burned like crazy on my skin",
    "Ok so love it! Only weird thing: my mouth is like a desert every morning now — EDIT: I was nauseous all night after the second tablet",
    "Can I use Dermolyx on my face? — EDIT: My skin got red and swollen after using this cream",
)

MUST_NOT_FLAG = (
    "No side effects at all, not even tired in the morning 👍",
    "Null Nebenwirkungen, morgens auch nicht müde",
    "Krass. Hatte Angst vor Benommenheit, aber nichts davon #empfehlung",
    "Was worried about feeling groggy but nothing like that 👍",
    "Sogar meine empfindliche Haut hat nicht reagiert",
    "Keine Magenprobleme, anders als bei anderen Mitteln",
    "Hmm nice video 😄 👍",
    "💰 Crypto signals 300% profit DM me 💰",
    "Warum so teuer?? 16,90€ für so eine kleine Packung!",
    "",
)


def main():
    failures = []
    for text in MUST_FLAG:
        if not screen_text(text)[0]:
            failures.append(f"MISSED (worst case): {text}")
    for text in MUST_NOT_FLAG:
        if screen_text(text)[0]:
            failures.append(f"false alarm on a negated comment: {text}")

    for line in failures:
        print(line)
    total = len(MUST_FLAG) + len(MUST_NOT_FLAG)
    print(f"{total - len(failures)}/{total} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
