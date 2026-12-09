import { Calendar, HeartHandshake, Pill } from "lucide-react";
import { getEventTypeMeta } from "../utils/time";

export function EventTypeIcon({
  type,
  className = "w-5 h-5",
}: {
  type: string;
  className?: string;
}) {
  if (type === "medication") return <Pill className={className} />;
  if (type === "appointment") return <Calendar className={className} />;
  return <HeartHandshake className={className} />;
}

export function EventTypeBadge({ type }: { type: string }) {
  const meta = getEventTypeMeta(type);
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${meta.badgeClass}`}
    >
      <EventTypeIcon type={type} className="w-3.5 h-3.5" />
      <span>{meta.label}</span>
    </span>
  );
}
