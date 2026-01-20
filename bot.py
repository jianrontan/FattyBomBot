import logging
from telegram import Update, Poll
from telegram.ext import Application, CommandHandler, PollAnswerHandler, ContextTypes
import config

logging.basicConfig(level=logging.INFO)

# Store active polls
active_polls = {}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Welcome message when users DM the bot"""
    if not update.message:
        return

    await update.message.reply_text(
        "👋 Hi! I help coordinate food orders.\n\n"
        "Use /foodpoll to create a poll in the group chat."
    )


async def foodpoll(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Create a food poll in the group chat"""

    if not update.message or not update.effective_chat or not update.effective_user:
        return

    # Check if command is from DM (not group)
    if update.effective_chat.type != "private":
        await update.message.reply_text("Please DM me to create polls!")
        return

    user = update.effective_user

    # Default food options (you can customize)
    options = ["McDonald's", "Fong Hup", "Subway", "KFC", "Not hungry"]

    # Send poll to the food group chat
    poll_message = await context.bot.send_poll(
        chat_id=config.FOOD_CHAT_ID,
        question="🍔 Food order poll - what do you want?",
        options=options,
        is_anonymous=True,  # Keep it anonymous
        allows_multiple_answers=False
    )

    # Check if poll was created successfully
    if not poll_message.poll:
        await update.message.reply_text("Failed to create poll. Please try again.")
        return

    # Store poll info
    active_polls[poll_message.poll.id] = {
        'creator_id': user.id,
        'creator_username': user.username or user.first_name,
        'options': options,
        'votes': {option: 0 for option in options},
        'message_id': poll_message.message_id
    }

    await update.message.reply_text(
        f"✅ Poll created in the group chat!\n"
        f"I'll notify you when {config.MIN_VOTES}+ people vote for something."
    )

    # Schedule poll closure after duration
    if context.job_queue:
        context.job_queue.run_once(
            close_poll,
            config.POLL_DURATION,
            data={'poll_id': poll_message.poll.id}
        )


async def handle_poll_answer(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Track poll answers and notify creator when threshold is met"""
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

    # Check if threshold met
    vote_count = poll_data['votes'][selected_option]
    if vote_count == config.MIN_VOTES:
        await context.bot.send_message(
            chat_id=poll_data['creator_id'],
            text=f"🎉 {selected_option} has {vote_count} votes!\n\n"
                 f"Ready to post the GrabFood order?"
        )


async def close_poll(context: ContextTypes.DEFAULT_TYPE):
    """Close poll after duration expires"""
    if not context.job or not context.job.data:
        return

    # Get poll_id from job data
    job_data = context.job.data
    if not isinstance(job_data, dict) or 'poll_id' not in job_data:
        return

    poll_id = job_data['poll_id']

    if poll_id in active_polls:
        poll_data = active_polls[poll_id]

        # Find winner
        winner = max(poll_data['votes'], key=poll_data['votes'].get)
        winner_votes = poll_data['votes'][winner]

        # Notify creator
        await context.bot.send_message(
            chat_id=poll_data['creator_id'],
            text=f"⏰ Poll closed!\n\n"
                 f"Winner: {winner} ({winner_votes} votes)\n"
                 f"Ready to post the order?"
        )

        # Clean up
        del active_polls[poll_id]


def main():
    # Create application
    app = Application.builder().token(config.BOT_TOKEN).build()

    # Add handlers
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("foodpoll", foodpoll))
    app.add_handler(PollAnswerHandler(handle_poll_answer))

    # Start bot
    print("Bot is running...")
    app.run_polling()


if __name__ == '__main__':
    main()
