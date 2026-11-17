import { Badge } from "@/components/ui/badge";
import { cn } from "cn";

const styles: Record<string, string> = {
  queued: "border-transparent bg-muted text-muted-foreground",
  processing: "border-transparent bg-primary/15 text-primary",
  completed: "border-transparent bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  failed: "border-transparent bg-destructive/15 text-destructive",
  cancelled: "border-transparent bg-muted text-muted-foreground",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <Badge
      variant="outline"
      className={cn("capitalize", status === "processing" && "animate-pulse", styles[status] ?? styles.queued)}
    >
      {status}
    </Badge>
  );
}
