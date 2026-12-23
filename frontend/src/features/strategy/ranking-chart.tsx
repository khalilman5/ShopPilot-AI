import { Bar, BarChart, CartesianGrid, Cell, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { ProductAssessment } from "@/api/types";
import { formatScore, productName } from "./labels";

/** Strategic index of each product (0-100), as computed by the backend. */
export function RankingChart({ products }: { products: readonly ProductAssessment[] }) {
  const data = [...products]
    .sort((a, b) => a.rank - b.rank)
    .map((product) => ({
      name: productName(product),
      score: product.strategic_score,
      selected: product.selected,
      eligible: product.eligible_for_promotion,
    }));
  return (
    <div className="h-[var(--chart-h)] w-full" style={{ "--chart-h": `${Math.max(140, data.length * 46 + 40)}px` } as React.CSSProperties} aria-hidden="true">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ top: 4, right: 48, bottom: 4, left: 8 }}>
          <CartesianGrid horizontal={false} stroke="var(--border)" />
          <XAxis type="number" domain={[0, 100]} tick={{ fill: "var(--muted-foreground)", fontSize: 12 }} axisLine={false} tickLine={false} />
          <YAxis type="category" dataKey="name" width={150} tick={{ fill: "var(--foreground)", fontSize: 12 }} axisLine={false} tickLine={false} />
          <Tooltip
            cursor={{ fill: "var(--surface)" }}
            contentStyle={{ background: "var(--card)", border: "1px solid var(--border)", borderRadius: 10, color: "var(--foreground)" }}
            formatter={(value) => [`${formatScore(Number(value))} / 100`, "Indice stratégique"]}
          />
          <Bar dataKey="score" radius={[0, 6, 6, 0]} barSize={22} isAnimationActive={false}>
            {data.map((entry) => (
              <Cell
                key={entry.name}
                fill={entry.selected ? "var(--brand-emerald)" : entry.eligible ? "var(--subtle)" : "var(--border)"}
              />
            ))}
            <LabelList dataKey="score" position="right" formatter={(value) => formatScore(Number(value))} fill="var(--foreground)" fontSize={12} />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
