"""Labelled paraphrases for the sourced IPL chatbot corpus."""

from backend.app.rag.chat import knowledge_index, retrieve_question

CASES = (
    ("Which city hosts the bidding event for the 2027 season?", "handbook-p2-s1"),
    ("What time does the 2027 IPL sale begin in India?", "handbook-p2-s1"),
    ("How many cricketers put their names forward for 2027?", "handbook-p2-s2"),
    ("When is the final 2027 shortlist expected to be public?", "handbook-p2-s2"),
    ("Which club can spend the most at the upcoming auction?", "handbook-p3-s1"),
    ("How many foreign-player vacancies were available before the 2027 auction?", "handbook-p3-s1"),
    ("Which side held on to the most players for 2027?", "handbook-p3-s2"),
    ("Who had seven overseas players after retaining its squad?", "handbook-p3-s2"),
    ("Which team lifted the trophy after chasing Gujarat in 2026?", "handbook-p4-s1"),
    ("How many balls were unused when Bengaluru won the 2026 final?", "handbook-p4-s1"),
    ("Is the tactical Impact Player substitution still in the rules for 2027?", "handbook-p4-s2"),
    ("What match payment does an Impact Player receive?", "handbook-p4-s2"),
    ("Where was the auction for the 2026 season supposed to take place?", "handbook-p5-s1"),
    ("What was the biggest reserve price band for the 2026 auction?", "handbook-p5-s1"),
    ("How many overseas players can start for a side under the 2026 conditions?", "handbook-p5-s2"),
)


def evaluate() -> tuple[float, float]:
    index = knowledge_index()
    ranks = []
    for question, expected in CASES:
        found = retrieve_question(index, question, limit=5)
        ranks.append(next((rank for rank, chunk in enumerate(found, 1)
                           if chunk["id"].split(":")[0] == expected), 0))
    return sum(0 < rank <= 3 for rank in ranks) / len(ranks), sum(
        1 / rank for rank in ranks if rank
    ) / len(ranks)


if __name__ == "__main__":
    hit, mrr = evaluate()
    print(f"IPL Q&A corpus · {len(CASES)} paraphrases · Hit@3 {hit:.3f} · MRR@5 {mrr:.3f}")
