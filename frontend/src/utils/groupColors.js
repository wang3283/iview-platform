// Experiment group colors (fixed by group index; shared by gallery cards and the group panel; the group name always shows with its color)
const GROUP_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']

/** Color of group idx (from 0); cycles after 8 groups */
export function groupColor (idx) {
  const i = Number(idx) || 0
  return GROUP_COLORS[((i % GROUP_COLORS.length) + GROUP_COLORS.length) % GROUP_COLORS.length]
}

export default GROUP_COLORS
