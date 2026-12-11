import { Calendar, HeartHandshake, Pill } from "lucide-react";
import { getEventTypeMeta } from "../utils/time";

export function EventTypeIcon({
  type,
  className = "w-5 h-5",
}: {
  type: string;
  className?: string;
}) {
  if (type === "medication") return <Pill className={className} aria-hidden />;
  if (type === "appointment") return <Calendar className={className} aria-hidden />;
  return <HeartHandshake className={className} aria-hidden />;
}

export function EventTypeBadge({ type }: { type: string }) {
  const meta = getEventTypeMeta(type);
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold ${meta.badgeClass}`}
    >
      <EventTypeIcon type={type} className="w-3.5 h-3.5" />
      <span>{meta.label}</span>
    </span>
  );
}

/** A square icon tile in the colour of the event type. */
export function EventTypeTile({
  type,
  size = "md",
}: {
  type: string;
  size?: "sm" | "md" | "lg";
}) {
  const meta = getEventTypeMeta(type);
  const box =
    size === "lg" ? "w-16 h-16 rounded-3xl" : size === "sm" ? "w-9 h-9 rounded-xl" : "w-11 h-11 rounded-2xl";
  const icon = size === "lg" ? "w-8 h-8" : size === "sm" ? "w-4 h-4" : "w-5 h-5";
  return (
    <span className={`shrink-0 inline-flex items-center justify-center ${box} ${meta.tileClass}`}>
      <EventTypeIcon type={type} className={icon} />
    </span>
  );
}
