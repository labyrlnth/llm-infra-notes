import matplotlib.pyplot as plt
import pandas as pd

# Filter for Q1 in 2024 and 2025
df_q1 = df[(df['quarter'] == 1) & (df['year'].isin([2024, 2025]))]

# Group by year and month to get sales count or revenue (let's use total price / revenue)
sales_comparison = df_q1.groupby(['year', 'month'])['price'].sum().unstack(level=0)

# Create the plot
fig, ax = plt.subplots(figsize=(8, 6))

# Plotting the data
sales_comparison.plot(kind='bar', ax=ax, width=0.8)

# Styling the plot
ax.set_title("Comparison of Q1 Coffee Sales Revenue (2024 vs 2025)", fontsize=14, pad=15)
ax.set_xlabel("Month", fontsize=12)
ax.set_ylabel("Total Revenue ($)", fontsize=12)
ax.legend(["2024", "2025"], title="Year")
ax.grid(axis='y', linestyle='--', alpha=0.7)

# Format x-axis labels
ax.set_xticklabels(['January', 'February', 'March'], rotation=0)

# Adjust layout
plt.tight_layout()

# Save the figure
plt.savefig('/home/antigravity/labyrlnth/llm-infra-notes/labs/02-chart-reflection-agent/.runs/20261215T210206Z_gemini-3.5-flash-lite__to__gemini-3.8-flash/chart_v1.png', dpi=300)

# Close the plot
plt.close()
