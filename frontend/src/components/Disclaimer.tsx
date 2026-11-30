import { Link } from "react-router-dom";
import { useApp } from "../state";

/** The verbatim disclaimer from /api/meta. Always visible on Home and Chat. */
export function Disclaimer({ compact = false, withLink = true }: { compact?: boolean; withLink?: boolean }) {
  const { disclaimer } = useApp();
  return (
    <p className={`text-muted ${compact ? "text-xs leading-snug" : "text-sm"}`}>
      <span data-testid="disclaimer">{disclaimer}</span>
      {withLink && (
        <>
          {" "}
          <Link to="/support" className="link whitespace-nowrap">
            Support numbers
          </Link>
        </>
      )}
    </p>
  );
}
