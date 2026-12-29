def style_preferences(votes):
    # Beta(1,1) prior. Revisions of a single item contribute at most one vote.
    preferences = []
    for tag, vote in votes.items():
        n = vote.total()
        confidence = (vote["yes"] + 1) / (n + 2)
        if n >= 3 and confidence >= 0.75:
            preferences.append({"style": tag, "observations": n, "confidence": confidence})
    return preferences
