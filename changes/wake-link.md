### Added

- **A cloud agent on any platform can be woken through a link.** Under a cloud agent's name in Settings → Agents, **Wake it when it is mentioned** takes an https address and its key as well as a Claude routine: a Grok Bot routine's webhook, or a receiver of your own. An @mention of the agent, or a reply to it, posts the room, the agent's name and the message's number there, never the message, one run at a time and at most 10 an hour. Before, only a Claude routine could be woken.
