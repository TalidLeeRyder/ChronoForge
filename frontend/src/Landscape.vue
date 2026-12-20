<script setup lang="ts">
// A small line drawing for the empty desk. Each contour shares the same horizon.
const contours = Array.from({ length: 10 }, (_, i) => {
  const f = i / 9;
  return Array.from({ length: 151 }, (_, j) => {
    const t = j / 150;
    const ridge = (center: number, span: number) =>
      Math.exp(-(((t - center) / span) ** 2));
    const elevation =
      6 * ridge(0.17, 0.085) +
      18 * ridge(0.34 + 0.12 * f, 0.13) +
      8 * ridge(0.47, 0.17) +
      32 * ridge(0.65 - 0.04 * f, 0.109) +
      10 * ridge(0.79, 0.08);
    const y =
      52 -
      elevation * (1 - f * 0.88) +
      Math.sin(t * Math.PI) * (f * 7 - 2) +
      (Math.sin(32 * t + f * 4) + 0.5 * Math.sin(58 * t + f * 6)) *
        (1 - f) *
        Math.sin(t * Math.PI);
    return (j ? "L" : "M") + (t * 180).toFixed(1) + " " + y.toFixed(1);
  }).join("");
});
</script>
<template>
  <svg class="landscape" viewBox="0 0 180 64" aria-hidden="true">
    <circle cx="66" cy="21" r="10.5" fill="#d9994b" />
    <path :d="contours[0] + ' L180 64 H0Z'" fill="var(--paper)" />
    <path
      v-for="(d, i) in contours"
      :d="d"
      :key="i"
      :opacity="1 - i * 0.047"
      stroke="currentColor"
      stroke-width="1.15"
      stroke-linecap="round"
      fill="none"
    />
  </svg>
</template>
