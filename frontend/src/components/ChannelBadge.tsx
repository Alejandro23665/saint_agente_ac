import type { Channel } from "../api/types";
import { CHANNEL_LABEL } from "../lib/inbox";
import { Icon } from "./Icon";

/** Marca de dónde escribió el cliente: WhatsApp o Instagram. */
export function ChannelBadge({ channel }: { channel: Channel }) {
  return (
    <span className={`channel-badge channel-${channel}`} title={`Por ${CHANNEL_LABEL[channel]}`}>
      <Icon name={channel === "instagram" ? "instagram" : "phone"} size={13} />
      {CHANNEL_LABEL[channel]}
    </span>
  );
}
