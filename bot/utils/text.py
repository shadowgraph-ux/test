def display_name(user): return " ".join(x for x in [user.first_name, user.last_name] if x) or user.username or str(user.id)
def privacy_text(): return "Privacy: your Telegram ID and Telegram-provided metadata are stored for routing, moderation and statistics. Message text and captions are stored for the admin message log. Delete your data with /delete_my_data."
