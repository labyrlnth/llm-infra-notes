import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np
import pandas as pd

# Filter for Q1 in 2024 and 2025
df_q1 = df[(df['quarter'] == 1) & (df['year'].isin([2024, 2025]))]

# Group by month and year
sales = df_q1.groupby(['month', 'year'])['price'].sum().unstack(level=1)

months = ['January', 'February', 'March']
x = np.arange(len(months))
width = 0.35

fig, ax = plt.subplots(figsize=(9, 6))

bars1 = ax.bar(
    x - width / 2,
    sales[2024],
    width,
    label='2024',
    color='#3B82F6',
    edgecolor='none'
)
bars2 = ax.bar(
    x + width / 2,
    sales[2025],
    width,
    label='2025',
    color='#10B981',
    edgecolor='none'
)

# Add value labels above bars
for bar in bars1:
    h = bar.get_height()
    ax.text(
        bar.get_x() + bar.get_width() / 2,
        h + 70,
        f"${h:,.0f}",
        ha='center',
        va='bottom',
        fontsize=10,
        fontweight='bold',
        color='#1E3A8A'
    )

for bar in bars2:
    h = bar.get_height()
    ax.text(
        bar.get_x() + bar.get_width() / 2,
        h + 70,
        f"${h:,.0f}",
        ha='center',
        va='bottom',
        fontsize=10,
        fontweight='bold',
        color='#065F46'
    )

# Add YoY growth annotations
for i, m in enumerate(sales.index):
    v24 = sales.loc[m, 2024]
    v25 = sales.loc[m, 2025]
    growth = ((v25 - v24) / v24) * 100
    top_y = max(v24, v25)
    ax.text(
        x[i],
        top_y + 400,
        f"+{growth:,.1f}% YoY",
        ha='center',
        va='bottom',
        fontsize=9,
        fontweight='semibold',
        color='#374151',
        bbox=dict(boxstyle='round,pad=0.25', facecolor='#F3F4F6', edgecolor='#D1D5DB')
    )

# Formatting axes
ax.set_xticks(x)
ax.set_xticklabels(months, fontsize=11)
ax.set_ylabel('Total Revenue ($)', fontsize=12, labelpad=10)
ax.yaxis.set_major_formatter(ticker.FuncFormatter(lambda v, p: f"${v:,.0f}"))

# Expand y-limit to accommodate labels
max_val = max(sales[2024].max(), sales[2025].max())
ax.set_ylim(0, max_val * 1.18)

# Styling and spines
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.spines['left'].set_color('#D1D5DB')
ax.spines['bottom'].set_color('#D1D5DB')
ax.grid(axis='y', linestyle='--', alpha=0.5, color='#9CA3AF')
ax.set_axisbelow(True)

ax.set_title(
    'Comparison of Q1 Coffee Sales Revenue (2024 vs 2025)',
    fontsize=14,
    fontweight='bold',
    pad=15
)
ax.legend(title='Year', frameon=True, facecolor='white', edgecolor='#E5E7EB', loc='upper left')

plt.tight_layout()
plt.savefig('/home/antigravity/labyrlnth/llm-infra-notes/labs/02-chart-reflection-agent/.runs/20261215T210206Z_gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v2.png', dpi=300)
plt.close()
