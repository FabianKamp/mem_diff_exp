# %%
import pandas as pd
import os
import matplotlib.pyplot as plt
import pingouin as pg 
import seaborn as sns
import json

# %%
#  set directories
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(script_dir))

# %%
# colors 
color_dict = {
    "semantic": "#E69F00", 
    "visual": "#0072B2", 
    "mixed": "#009E73", 
    "difference": "#000000",
    "long": "#000000", 
    "short": "#7474744B", 
}

colors_palette = list(color_dict.values())
sns.set_palette(colors_palette)
sns.set_theme(style="ticks")

# fonts
plt.rcParams['svg.fonttype'] = 'none'

# %%
# analyse 
demo = pd.read_csv("./output_data/demographics/demographics_anonymized.csv")

# exclude bad sessions
with open("./output_data/excluded_sessions/exclude_sessions_v1.json", "r") as file:
    excluded = json.load(file)["to_exclude"]
demo = demo.loc[~demo.session_id.isin(excluded)]

age = demo["Age"]
sex = demo["Sex"].value_counts(dropna=False)

summary = (
    f"Participants included in the analysis n={len(demo)} "
    f"({sex.get('Female', 0)} female, {sex.get('Male', 0)} male, "
    f"mean age={age.mean():.1f}, age range={age.min():.0f}-{age.max():.0f})"
)

print(summary)

with open("./docs/demographics_summary.md", "w") as f:
    f.write(summary)




# %%
