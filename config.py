import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
VOTE_THRESHOLDS = [int(x) for x in os.getenv("VOTE_THRESHOLDS", "3,5,8").split(",")]
GROUPS_FILE = "groups.json"