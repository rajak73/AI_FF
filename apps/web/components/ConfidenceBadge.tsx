export function ConfidenceBadge({ confidence }: { confidence: "high" | "low" }) {
  return (
    <span
      className={`ml-2 rounded px-2 py-0.5 text-xs ${
        confidence === "high" ? "bg-green-100 text-green-700" : "bg-amber-100 text-amber-700"
      }`}
    >
      {confidence === "high" ? "looks right" : "please confirm"}
    </span>
  );
}
