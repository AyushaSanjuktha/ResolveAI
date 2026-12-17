import { Link } from "react-router-dom";
import { Compass } from "lucide-react";

import { EmptyState } from "@/components/ui";

export default function NotFoundPage() {
  return (
    <EmptyState
      icon={Compass}
      title="Page not found"
      description="The page you were looking for does not exist."
      action={
        <Link
          to="/"
          className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90"
        >
          Back to dashboard
        </Link>
      }
    />
  );
}