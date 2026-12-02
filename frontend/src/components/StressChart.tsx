import { useId, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, type TooltipContentProps } from "recharts";
import { longDate, weekdayShort } from "../lib/dates";
import type { MoodDay, Theme } from "../types";

// Chart inks per theme, read from the same tokens as index.css (SVG attributes get plain hex).
// Line contrast against the card: calm 8.0:1, focus 8.7:1, night 6.4:1, sanctuary 7.4:1.
const INK: Record<Theme, { line: string; grid: string; axis: string; surface: string; cursor: string }> = {
  calm: { line: "#24506A", grid: "#E8DDCB", axis: "#3E5868", surface: "#FDF6EC", cursor: "#6F8794" },
  focus: { line: "#2F4A5A", grid: "#E6E0D4", axis: "#46545E", surface: "#FDF6EC", cursor: "#6F7D86" },
  night: { line: "#C3B2E0", grid: "#3A4867", axis: "#C3C9DC", surface: "#26344F", cursor: "#8C97B5" },
  sanctuary: { line: "#E0A563", grid: "#4A3A2E", axis: "#D6C2AD", surface: "#2A2019", cursor: "#A88E74" },
};

interface Point {
  date: string;
  day: string;
  stress: number | null;
}

function ChartTooltip({ active, payload }: TooltipContentProps<number, string>) {
  if (!active || !payload?.length) return null;
  const p = payload[0]!.payload as Point;
  return (
    <div className="rounded-lg border border-line bg-card px-3 py-2 text-sm shadow-sm">
      <p className="text-base font-semibold tabular-nums">{p.stress != null ? `${p.stress.toFixed(1)} / 10` : "No check-in"}</p>
      <p className="text-muted">{longDate(p.date)}</p>
    </div>
  );
}

/**
 * Weekly stress line, 1-10. One series, so no legend: the title names it. Missing days are gaps
 * (the line never bridges them). A table view carries every value without hovering.
 */
export function StressChart({ days, theme }: { days: MoodDay[]; theme: Theme }) {
  const ink = INK[theme] ?? INK.calm;
  const data: Point[] = days.map((d) => ({ date: d.date, day: weekdayShort(d.date), stress: d.stress }));
  const lastIndex = data.reduce((acc, p, i) => (p.stress != null ? i : acc), -1);
  const hasAny = lastIndex >= 0;
  const [showTable, setShowTable] = useState(false);
  const titleId = useId();
  const tableId = useId();

  return (
    <figure data-testid="stress-chart" aria-labelledby={titleId} className="m-0">
      <figcaption id={titleId} className="font-serif text-xl font-semibold">
        Stress this week{" "}
        <span className="block font-sans text-sm font-normal text-muted sm:inline">(1 = calm, 10 = very stressed)</span>
      </figcaption>
      <div className="relative mt-3 h-[220px] w-full" aria-hidden={!hasAny}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 16, right: 20, bottom: 4, left: -16 }}>
            <CartesianGrid vertical={false} stroke={ink.grid} strokeWidth={1} />
            <XAxis
              dataKey="day"
              tickLine={false}
              axisLine={{ stroke: ink.grid }}
              tick={{ fill: ink.axis, fontSize: 12 }}
              interval={0}
              padding={{ left: 12, right: 12 }}
            />
            <YAxis
              domain={[1, 10]}
              ticks={[1, 4, 7, 10]}
              tickLine={false}
              axisLine={false}
              tick={{ fill: ink.axis, fontSize: 12 }}
              width={44}
              allowDecimals={false}
            />
            <Tooltip content={(props) => <ChartTooltip {...(props as TooltipContentProps<number, string>)} />} cursor={{ stroke: ink.cursor, strokeWidth: 1 }} isAnimationActive={false} />
            <Line
              type="linear"
              dataKey="stress"
              name="Stress"
              stroke={ink.line}
              strokeWidth={2}
              strokeLinecap="round"
              strokeLinejoin="round"
              connectNulls={false}
              isAnimationActive={false}
              dot={{ r: 4, fill: ink.line, stroke: ink.surface, strokeWidth: 2 }}
              activeDot={{ r: 6, fill: ink.line, stroke: ink.surface, strokeWidth: 2 }}
              label={(props: { x?: number | string; y?: number | string; index?: number; value?: unknown }) => {
                if (props.index !== lastIndex || typeof props.value !== "number") return <g key={`l-${props.index}`} />;
                return (
                  <text
                    key={`l-${props.index}`}
                    x={Number(props.x)}
                    y={Number(props.y) - 12}
                    textAnchor="middle"
                    fill={ink.axis}
                    fontSize={12}
                    fontWeight={600}
                  >
                    {props.value.toFixed(1)}
                  </text>
                );
              }}
            />
          </LineChart>
        </ResponsiveContainer>
        {!hasAny && (
          <p className="absolute inset-0 flex items-center justify-center px-6 text-center text-muted">
            No check-ins this week yet. Your stress line will appear here.
          </p>
        )}
      </div>
      <button
        type="button"
        className="mt-2 text-sm font-semibold underline underline-offset-4"
        aria-expanded={showTable}
        aria-controls={tableId}
        onClick={() => setShowTable((s) => !s)}
      >
        {showTable ? "Hide table" : "Show as table"}
      </button>
      <div id={tableId} hidden={!showTable}>
        <table className="mt-2 w-full text-left text-sm">
          <caption className="sr-only">Daily stress, last 7 days</caption>
          <thead>
            <tr className="border-b border-line">
              <th scope="col" className="py-1.5 font-semibold">
                Day
              </th>
              <th scope="col" className="py-1.5 text-right font-semibold">
                Stress (1-10)
              </th>
            </tr>
          </thead>
          <tbody>
            {data.map((p) => (
              <tr key={p.date} className="border-b border-line last:border-0">
                <td className="py-1.5">{longDate(p.date)}</td>
                <td className="py-1.5 text-right tabular-nums">{p.stress != null ? p.stress.toFixed(1) : "No check-in"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
