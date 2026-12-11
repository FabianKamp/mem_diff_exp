# %% 
# loading packages
import os
import json
import pandas as pd
import pingouin as pg 
from tabulate import tabulate
import matplotlib.pyplot as plt
import seaborn as sns

# %%
#  set working directory
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(os.path.dirname(script_dir))

# %%
# plot/output settings
# theme
sns.set_theme(style="ticks")
plt.rcParams['svg.fonttype'] = 'none' # for post processing 
FIG_SIZE = (7,3) # for a5 landscape layout

# colors 
COLOR_PALETTE = {
    "semantic": "#E69F00", 
    "visual": "#0072B2", 
    "mixed": "#009E73", 
    "long": "#000000", 
    "short": "#FF40CF", 
}

# format table 
def as_table(df): 
    return tabulate(df, headers='keys', tablefmt='github', floatfmt='.3g', showindex=False).replace('_', ' ')

# %%
# convenience function to load data

def load_data():
    # load data - visual vs. semantic
    vs_data = pd.read_csv("./output_data/aggregated/aggregated_v1_vs.csv")
    mixed_data = pd.read_csv("./output_data/aggregated/aggregated_v1_mixed.csv")

    # exclude bad sessions
    with open("./output_data/excluded_sessions/exclude_sessions_v1.json", "r") as file:
        excluded = json.load(file)["to_exclude"]

    print(f"Before exclusion: {vs_data.session_id.nunique()} sessions")
    vs_data = vs_data.loc[~vs_data.session_id.isin(excluded)]
    mixed_data = mixed_data.loc[~mixed_data.session_id.isin(excluded)]
    print(f"After exclusion: {vs_data.session_id.nunique()} sessions")

    # concat data files
    ## RECODING MIXED: SEMANTIC == HIT
    mixed_data["rt_hit_thresh"], mixed_data["rt_error_thresh"] = mixed_data["rt_semantic_thresh"], mixed_data["rt_visual_thresh"]

    rel_cols = ["session_id", "time", "condition_name", "condition", "rt_hit_thresh", "rt_error_thresh"]
    complete_data = pd.concat([vs_data[rel_cols], mixed_data[rel_cols]])

    complete_data = complete_data.assign(
        condition_name = pd.Categorical(
            complete_data.condition_name,
            categories=['semantic', 'visual', 'mixed'],  
            ordered=True
        ),
        encoding_time = pd.Categorical(
            complete_data.time.map({.4: "short", 2.: "long"}),
            categories=['long', 'short'],  
            ordered=True
        )
    )

    # transform RT to wide format
    complete_data = (complete_data
        .rename(columns=dict(rt_hit_thresh="hit",rt_error_thresh="error"))
        .melt(id_vars=["session_id", "time", "encoding_time", "condition", "condition_name"], 
              value_vars=["hit", "error"], value_name="rt", var_name="response")
    )

    complete_data["rt"] /= 1000

    return complete_data

complete_data = load_data()
print("Total n = ", complete_data.session_id.nunique())

# %%
#### PURE CONDITIONS ####
# HIT REACTION TIME
result_str = "# WM REACTION TIME TABLES: VISUAL vs SEMANTIC"

# WITHOUT MIXED
# DESCRIPTIVE
pure_data = complete_data.loc[(complete_data.condition_name!="mixed")&(complete_data.response=="hit")]
descriptive = pure_data.groupby(['condition_name', 'encoding_time'], observed=True)['rt'].describe().reset_index()
result_str += "\n\n## DESCRIPTIVE: RT CORRECT RESPONSES\n"
result_str += as_table(descriptive)

# REPEATED MEASURES ANOVA 
rm_anova = pg.rm_anova(
    data=pure_data, 
    dv='rt', 
    within=['condition_name', 'encoding_time'],
    subject='session_id',
    )
result_str += "\n\n## RM ANOVA: RT CORRECT RESPONSES\n"
rel_cols = ['Source', 'ddof1', 'ddof2', 'F', 'p_unc', 'ng2']
result_str += as_table(rm_anova[rel_cols])

# POST-HOC pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=pure_data,
    dv='rt',
    within=['condition_name', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )
result_str += "\n\n## POSTHOC: RT CORRECT RESPONSES\n"
result_str += as_table(posthocs[['Contrast', 'condition_name', 'A', 'B', 'T', 'dof', 'p_unc', 'cohen']])

### MIXED CONDITION ####
result_str += "\n\n# WM REACTION TIME TABLES: MIXED"

# DESCRIPTIVE
mixed_data = complete_data.loc[complete_data.condition_name=="mixed"].copy()
mixed_data["response"] = mixed_data["response"].map(dict(hit="semantic", error="visual"))

descriptive = mixed_data.groupby(['response', 'encoding_time'], observed=True)['rt'].describe().reset_index()
result_str += "\n\n## DESCRIPTIVE: RT MIXED RESPONSES\n"
result_str += as_table(descriptive)

# REPEATED MEASURES ANOVA 
rm_anova = pg.rm_anova(
    data=mixed_data, 
    dv='rt', 
    within=['response', 'encoding_time'],
    subject='session_id',
    )
result_str += "\n\n## RM ANOVA: RT MIXED RESPONSES\n"
rel_cols = ['Source', 'ddof1', 'ddof2', 'F', 'p_unc', 'ng2']
result_str += as_table(rm_anova[rel_cols])

# POST-HOC pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=mixed_data,
    dv='rt',
    within=['response', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )
result_str += "\n\n## POSTHOC: RT MIXED RESPONSES\n"
result_str += as_table(posthocs[['Contrast', 'response', 'A', 'B', 'T', 'dof', 'p_unc', 'cohen']])

# write out
print(result_str)
OUTNAME_MD = "wm_reaction_time_tables.md"
with open(f'results/v1/{OUTNAME_MD}', 'w') as md: 
    md.write(result_str)

# %%
# SIMPLE BARPLOT
fig, (a,b) = plt.subplots(1,2,sharey=True,figsize=FIG_SIZE)
sns.barplot(
    data=pure_data,
    x="condition_name",
    y="rt",
    order=["semantic", "visual"],
    hue="encoding_time",
    palette=COLOR_PALETTE,
    errorbar=("ci", 95),
    capsize=0.3,
    err_kws={"linewidth": 1.5}, 
    ax=a
)
a.set_title("Pure")
a.set_ylim(bottom=1, top=1.8)

sns.barplot(
    data=mixed_data,
    x="response",
    y="rt",
    order=["semantic", "visual"],
    hue="encoding_time",
    palette=COLOR_PALETTE,
    errorbar=("ci", 95),
    capsize=0.3,
    err_kws={"linewidth": 1.5},
    ax=b
)
b.set_title("Mixed")
b.set_ylim(bottom=1, top=1.8)
b.set_xticklabels(["semantic", "visual"])

# save figure for postprocessing
OUTNAME_BARPLOT = "wm_reaction_times"
fig.savefig(f"figures/v1/{OUTNAME_BARPLOT}.pdf", bbox_inches="tight", facecolor="white")

# %%
# ARCHIVED
# Code below has been archived
if input("Run archived code? (y/n): ").lower() != 'y':
    raise SystemExit("Skipping archived code.")

# %%
bar = plt.figure(figsize=FIG_SIZE)

sns.barplot(
    data=complete_data.loc[complete_data.condition_name == "mixed"],
    x="response",
    y="rt",
    order=["hit", "error"],
    hue="encoding_time",
    palette=COLOR_PALETTE,
    errorbar=("ci", 95),
    capsize=0.3,
    err_kws={"linewidth": 1.5}
)
b.set_xticklabels(["semantic", "visual"])

# %%
vs_data = pd.read_csv("./output_data/aggregated/aggregated_v1_vs.csv")
mixed_data = pd.read_csv("./output_data/aggregated/aggregated_v1_mixed.csv")

# exclude bad sessions
with open("./output_data/excluded_sessions/exclude_sessions_v1.json", "r") as file:
    excluded = json.load(file)["to_exclude"]

vs_data = vs_data.loc[~vs_data.session_id.isin(excluded)]

mixed_data = mixed_data.loc[~mixed_data.session_id.isin(excluded)]
mixed_data = mixed_data.melt(
    id_vars=["session_id", "time"], 
    value_vars=["rt_semantic_thresh", "rt_visual_thresh"], 
    value_name="reaction_time_thresh", 
    var_name="response"
    )
mixed_data["response"] = mixed_data.response.str.split('_').str[1]


# %%
# quick check 
plt.figure()
sns.boxplot(
    data=vs_data,
    x="time",
    y="rt_hit_thresh",
    hue="condition_name",
    palette=colors_palette[:2]
)
sns.stripplot(
    data=vs_data,
    x="time",
    y="rt_hit_thresh",
    hue="condition_name",
    palette=colors_palette[:2],
    dodge=True,
    alpha=0.6,
    legend=False
)
plt.title("Median Time")

# %%
# fig, ax = plt.subplots()
# sns.barplot(
#     data=vs_data,
#     x="time",
#     y="rt_hit_thresh",
#     hue="condition_name",
#     palette=colors_palette[:2],
#     ax=ax
# )
# ax.set_ylim(500, None)
# plt.title("Median Time Thresholded")

outname = "rt_visual_semantic"
sns.set_theme(style="whitegrid")
plt.figure(figsize=(6, 4))
bar = sns.barplot(
    data=vs_data, 
    x="time", 
    y="rt_hit_thresh", 
    hue="condition_name", 
    native_scale=True,
    palette=colors_palette[:2],
    errorbar=("ci", 95),
    edgecolor="white",
    linewidth=1.5,
    width=0.8,
    capsize=0.1,          # adds caps to error bars
    err_kws={"linewidth": 1.5}
)

bar.set_xlabel("Encoding Time (s)", fontsize=11)
bar.set_ylabel("Reaction Time [hits]", fontsize=11)
bar.set_xticks([0.4, 2])
bar.set_xticklabels(["0.4", "2.0"])
bar.yaxis.grid(True, alpha=0.7)
bar.xaxis.grid(False)
bar.set_axisbelow(True)
bar.legend(frameon=True, fancybox=False, edgecolor="gray")
bar.set_ylim(600, 2000)

sns.despine()
plt.tight_layout()

# save figure
plt.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight", facecolor="white")
plt.show()

# save data
vs_data[["session_id", "time", "rt_hit_thresh", "condition_name"]].to_csv(f"figures/v1_final/{outname}.csv", index=False)


# %%
import scipy.stats as stats
vs_data = vs_data.assign(
    condition_name = pd.Categorical(
        vs_data.condition_name,
        categories=['visual', 'semantic'],  
        ordered=True
    ),
    encoding_time = pd.Categorical(
        vs_data["time"].map({.4: "short", 2.: "long"}),
        categories=['short', 'long'],  
        ordered=True
    )
)

# %% 
# 1. Repeated measures ANOVA
rm_anova = pg.rm_anova(
    data=vs_data, 
    dv='rt_hit_thresh', 
    within=['condition_name', 'encoding_time'],
    subject='session_id'
    )
print(rm_anova)
print("\n")

# 2. Post-hoc pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=vs_data, 
    dv='rt_hit_thresh',
    within=['condition_name', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )
print(posthocs)

# 3. Save results
rm_anova.to_csv(f'results/v1/{outname}_rm_anova.csv')
posthocs.to_csv(f'results/v1/{outname}_posthocs.csv')


#%% MIXED
outname = "rt_direct_comparison"

mixed_data = mixed_data.assign(
    response = pd.Categorical(
        mixed_data.response,
        categories=['visual', 'semantic'],  
        ordered=True
    ),
    encoding_time = pd.Categorical(
        mixed_data["time"].map({.4: "short", 2.: "long"}),
        categories=['short', 'long'],  
        ordered=True
    )
)

plt.figure()
sns.boxplot(
    data=mixed_data, 
    x="time",
    y="reaction_time_thresh", 
    hue="response",
    palette=colors_palette[:2]
)
plt.title("Mixed condition")

# %%
sns.set_theme(style="whitegrid")
plt.figure(figsize=(6, 4))
bar = sns.barplot(
    data=mixed_data, 
    x="time", 
    y="reaction_time_thresh", 
    hue="response", 
    native_scale=True,
    palette=colors_palette[:2],
    errorbar=("ci", 95),
    edgecolor="white",
    linewidth=1.5,
    width=0.8,
    capsize=0.1,          # adds caps to error bars
    err_kws={"linewidth": 1.5}
)

bar.set_xlabel("Encoding Time (s)", fontsize=11)
bar.set_ylabel("Reaction Time", fontsize=11)
bar.set_xticks([0.4, 2])
bar.set_xticklabels(["0.4", "2.0"])
bar.yaxis.grid(True, alpha=0.7)
bar.xaxis.grid(False)
bar.set_axisbelow(True)
bar.legend(title="Response", frameon=True, fancybox=False, edgecolor="gray")
bar.set_ylim(600, 2000)

sns.despine()
plt.tight_layout()

# save figure
plt.savefig(f"figures/v1_final/{outname}.pdf", bbox_inches="tight", facecolor="white")
plt.show()

# save data
mixed_data[["session_id", "time", "reaction_time_thresh", "response"]].to_csv(f"figures/v1_final/{outname}.csv", index=False)


#%%

# 1. Repeated measures ANOVA
rm_anova = pg.rm_anova(
    data=mixed_data, 
    dv='reaction_time_thresh', 
    within=['response', 'encoding_time'],
    subject='session_id'
    )

print(rm_anova)
print("\n")

# 2. Post-hoc pairwise comparisons with Cohen's d
posthocs = pg.pairwise_tests(
    data=mixed_data, 
    dv='reaction_time_thresh',
    within=['response', 'encoding_time'],
    subject='session_id',
    effsize='cohen'
    )

print(posthocs)


# 3. Save results
rm_anova.to_csv(f'results/v1/{outname}_rm_anova.csv')
posthocs.to_csv(f'results/v1/{outname}_posthocs.csv')

# %%
# test difference in the mixed condition
mixed_data["time_condition"] = mixed_data.encoding_time.map({400:"short", 2000:"long"})
mixed_data["rt_diff"] = mixed_data.rt_semantic - mixed_data.rt_visual

model = smf.ols('rt_diff ~ 1', data=mixed_data).fit()
print(model.summary())

# same with scipy stats
cond1 = mixed_data['rt_semantic']
cond2 = mixed_data['rt_visual']

t_stat, p_value = ttest_rel(cond2, cond1)
print(f"t = {t_stat:.3f}, p = {p_value:.4f}")
# %%
