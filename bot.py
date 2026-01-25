import logging
import json
import os
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, Message
from telegram.ext import (
    Application,
    CommandHandler,
    PollAnswerHandler,
    CallbackQueryHandler,
    MessageHandler,
    filters,
    ContextTypes
)
import config

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)

active_polls = {}
pending_polls = {}


def load_groups():
    """Load registered groups from JSON file"""
    if os.path.exists(config.GROUPS_FILE):
        try:
            with open(config.GROUPS_FILE, 'r') as f:
                return json.load(f)
        except json.JSONDecodeError:
            # File exists but is empty/corrupted, return empty dict
            logging.warning("groups.json is corrupted, starting fresh")
            return {}
    return {}


def save_groups(groups):
    """Save registered groups to JSON file"""
    with open(config.GROUPS_FILE, 'w') as f:
        json.dump(groups, f, indent=2)


groups = load_groups()


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Welcome message when users DM the bot"""
    if not update.message:
        return

    await update.message.reply_text(
        "👋 Hi! I help coordinate food orders.\n\n"
        "Use /foodpoll to create a poll in your group chats.\n\n"
        "Add me to your food group chats to get started!"
    )


async def on_bot_added(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Detect when bot is added to a group and save it"""
    if not update.message or not update.effective_chat:
        return

    chat = update.effective_chat

    if update.message.new_chat_members:
        for member in update.message.new_chat_members:
            if member.id == context.bot.id:
                chat_id = str(chat.id)
                groups[chat_id] = {
                    'name': chat.title or 'Unnamed Group',
                    'id': chat.id
                }
                save_groups(groups)

                await update.message.reply_text(
                    f"✅ Food Poll Bot activated!\n\n"
                    f"Group: {chat.title}\n"
                    f"Members can now DM me to create food polls here!"
                )
                return


async def foodpoll(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Create a food poll - shows groups user is in"""

    if not update.message or not update.effective_chat or not update.effective_user:
        return

    # Must be used in DM, not in groups
    if update.effective_chat.type != "private":
        await update.message.reply_text("Please DM me to create polls!")
        return

    # Check if bot is in any groups
    if not groups:
        await update.message.reply_text(
            "I'm not in any groups yet!\n\n"
            "Add me to your food group chats first, then try again."
        )
        return

    user = update.effective_user

    # Filter groups - only show groups the user is actually in
    user_groups = {}
    for chat_id, data in groups.items():
        try:
            # Check if user is a member of this group
            member = await context.bot.get_chat_member(int(chat_id), user.id)

            # Include if user is member/admin/creator
            if member.status in ['member', 'administrator', 'creator']:
                user_groups[chat_id] = data
        except Exception as e:
            # User not in this group or group doesn't exist anymore
            logging.warning(
                f"Could not check membership for {data['name']}: {e}")
            continue

    # No groups in common?
    if not user_groups:
        await update.message.reply_text(
            "You're not in any groups that I'm in!\n\n"
            "Make sure you and I are both in the same group chat."
        )
        return

    # Create buttons for each group
    keyboard = []
    for chat_id, data in user_groups.items():
        keyboard.append([
            InlineKeyboardButton(
                data['name'],
                callback_data=f"selectgroup_{chat_id}"
            )
        ])

    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "Which group do you want to create a poll in?",
        reply_markup=reply_markup
    )


async def handle_group_selection(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User clicked a group button - ask for options"""
    query = update.callback_query

    if not query or not query.data:
        return

    await query.answer()

    if not query.data.startswith("selectgroup_"):
        return

    selected_chat_id = query.data.replace("selectgroup_", "")

    if selected_chat_id not in groups:
        if isinstance(query.message, Message):
            await query.message.edit_text("❌ That group is no longer available.")
        return

    user = update.effective_user
    if not user:
        return

    pending_polls[user.id] = {
        'group_id': selected_chat_id,
        'group_name': groups[selected_chat_id]['name']
    }

    if isinstance(query.message, Message):
        await query.message.edit_text(
            f"📝 Creating poll for {groups[selected_chat_id]['name']}\n\n"
            f"Send me your poll options in this format:\n"
            f"- McDonald's\n"
            f"- Fong Hup\n"
            f"- Subway\n\n"
            f"Minimum 2 options, maximum 10 options."
        )


async def handle_poll_options(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """User sent poll options - create the poll"""
    if not update.message or not update.effective_user or not update.message.text:
        return

    user = update.effective_user

    if user.id not in pending_polls:
        return

    poll_info = pending_polls[user.id]
    text = update.message.text

    lines = text.strip().split('\n')
    options = []

    for line in lines:
        line = line.strip()
        if line.startswith('-'):
            option = line[1:].strip()
            if option:
                options.append(option)

    if len(options) < 2:
        await update.message.reply_text(
            "❌ You need at least 2 options!\n\n"
            "Please send your options again."
        )
        return

    if len(options) > 10:
        await update.message.reply_text(
            "❌ Maximum 10 options allowed!\n\n"
            "Please send fewer options."
        )
        return

    try:
        poll_message = await context.bot.send_poll(
            chat_id=int(poll_info['group_id']),
            question="🍔 Food order poll - what do you want?",
            options=options,
            is_anonymous=False,
            allows_multiple_answers=False
        )

        if not poll_message.poll:
            await update.message.reply_text("❌ Failed to create poll.")
            del pending_polls[user.id]
            return

        active_polls[poll_message.poll.id] = {
            'creator_id': user.id,
            'creator_username': user.username or user.first_name,
            'options': options,
            'votes': {option: 0 for option in options},
            'message_id': poll_message.message_id,
            'group_name': poll_info['group_name']
        }

        await update.message.reply_text(
            f"✅ Poll created in {poll_info['group_name']}!\n\n"
            f"I'll notify you when options hit vote milestones!"
        )

        del pending_polls[user.id]

    except Exception as e:
        logging.error(f"Error creating poll: {e}")
        await update.message.reply_text(
            f"❌ Couldn't create poll. Make sure I'm still in the group!"
        )
        del pending_polls[user.id]


async def handle_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Track poll votes and notify creator at thresholds"""
    if not update.poll_answer:
        return

    answer = update.poll_answer
    poll_id = answer.poll_id

    if poll_id not in active_polls:
        return

    poll_data = active_polls[poll_id]
    selected_option = poll_data['options'][answer.option_ids[0]]

    # Update vote count
    poll_data['votes'][selected_option] += 1
    vote_count = poll_data['votes'][selected_option]

    # Check if we hit a threshold
    if vote_count in config.VOTE_THRESHOLDS:
        # Determine message based on threshold
        if vote_count == 3:
            message = f"🔥 {selected_option} has {vote_count} votes in {poll_data['group_name']}!"
        elif vote_count == 5:
            message = f"🎉 {selected_option} has {vote_count} votes in {poll_data['group_name']}!\n\nMight qualify for delivery discounts!"
        elif vote_count == 8:
            message = f"🚀 {selected_option} has {vote_count} votes in {poll_data['group_name']}!\n\nGood for bigger group discounts!"
        else:
            message = f"✨ {selected_option} has {vote_count} votes in {poll_data['group_name']}!"

        await context.bot.send_message(
            chat_id=poll_data['creator_id'],
            text=message
        )


def main():
    """Start the bot"""
    # Check if token exists
    if not config.BOT_TOKEN:
        print("❌ ERROR: BOT_TOKEN not found in .env file!")
        print("Please create a .env file with your bot token.")
        return

    app = Application.builder().token(config.BOT_TOKEN).build()

    # Command handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("foodpoll", foodpoll))

    # New member detection
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS, on_bot_added))

    # Button clicks
    app.add_handler(CallbackQueryHandler(handle_group_selection))

    # Text messages (poll options) - not commands
    app.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND, handle_poll_options))

    # Poll votes
    app.add_handler(PollAnswerHandler(handle_poll_answer))

    print("🤖 Bot is running...")
    app.run_polling()


if __name__ == '__main__':
    main()
