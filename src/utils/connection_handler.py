"""
Connection handler utility for managing Discord bot reconnections.
Provides additional resilience for network interruptions.
"""

import asyncio
import datetime
import logging

logger = logging.getLogger('chores-bot')


class ConnectionHandler:
    """Handle connection issues and provide reconnection strategies."""

    # docker healthcheck reads the mtime of this file, keep in sync with docker-compose.yml
    HEARTBEAT_FILE = "/tmp/chores-bot-heartbeat"
    HEARTBEAT_INTERVAL_SECONDS = 60

    def __init__(self, bot):
        self.bot = bot
        self.connection_history = []
        self.last_successful_connect = None
        self.total_disconnects = 0

    def log_connection_event(self, event_type: str):
        """Log connection events for monitoring."""
        timestamp = datetime.datetime.now()
        self.connection_history.append({
            'timestamp': timestamp,
            'event': event_type
        })

        # keep only last 100 events
        if len(self.connection_history) > 100:
            self.connection_history = self.connection_history[-100:]

        logger.info(f"Connection event: {event_type} at {timestamp}")

    def get_uptime(self) -> datetime.timedelta:
        """Get bot uptime since last successful connection."""
        if self.last_successful_connect:
            return datetime.datetime.now() - self.last_successful_connect
        return datetime.timedelta(0)

    def get_connection_stats(self) -> dict:
        """Get connection statistics."""
        return {
            'total_disconnects': self.total_disconnects,
            'uptime': self.get_uptime(),
            'last_successful_connect': self.last_successful_connect,
            'recent_events': self.connection_history[-10:]
        }

    async def on_connect(self):
        """Handle successful connection."""
        self.last_successful_connect = datetime.datetime.now()
        self.log_connection_event('CONNECTED')
        logger.info("✅ Successfully connected to Discord")

    async def on_disconnect(self):
        """Handle disconnection."""
        self.total_disconnects += 1
        self.log_connection_event('DISCONNECTED')
        logger.warning(f"⚠️ Disconnected from Discord (total disconnects: {self.total_disconnects})")

    async def on_resumed(self):
        """Handle connection resume."""
        self.log_connection_event('RESUMED')
        uptime = self.get_uptime()
        logger.info(f"✅ Connection resumed (uptime: {uptime})")

    async def write_heartbeat(self):
        """Touch the heartbeat file while connected so docker can tell a live bot from a stuck one."""
        while True:
            if self.bot.is_ready():
                try:
                    with open(self.HEARTBEAT_FILE, 'w', encoding='utf-8') as f:
                        f.write(datetime.datetime.now().isoformat())
                except OSError as e:
                    logger.warning(f"Could not write heartbeat file: {e}")
            await asyncio.sleep(self.HEARTBEAT_INTERVAL_SECONDS)

    async def monitor_connection_health(self):
        """Periodically monitor connection health."""
        while True:
            await asyncio.sleep(300)  # check every 5 minutes

            if not self.bot.is_ready():
                logger.warning("⚠️ Bot is not in ready state")
                continue

            stats = self.get_connection_stats()
            uptime = stats['uptime']
            logger.info(f"Connection health check - Uptime: {uptime}, Disconnects: {stats['total_disconnects']}")

            # log warning if too many recent disconnects
            recent_disconnects = sum(1 for event in stats['recent_events']
                                     if event['event'] == 'DISCONNECTED')
            if recent_disconnects > 3:
                logger.warning(f"⚠️ High disconnect rate detected: {recent_disconnects} in last 10 events")


async def setup_connection_monitoring(bot):
    """Set up connection monitoring for the bot."""
    handler = ConnectionHandler(bot)

    bot.loop.create_task(handler.monitor_connection_health())
    bot.loop.create_task(handler.write_heartbeat())

    logger.info("Connection monitoring initialized")
    return handler