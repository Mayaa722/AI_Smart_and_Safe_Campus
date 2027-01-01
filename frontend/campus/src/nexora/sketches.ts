/** Drawings beside a concept (update PROMPT: "Use only the set in art/sketches/, matched by a list that a person can
 * check. No good match: no drawing."). This list IS that check: each drawing with the words of a concept it fits.
 * A concept matches only when one of the words is in its name. Waiting for a person to check it (2027-01-02). */
const SKETCHES = import.meta.glob('./art/sketches/*.svg', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;

export const SKETCH_WORDS: Record<string, string[]> = {
  recall: ['recall', 'sensitivity'],
  tree: ['decision tree', 'random forest'],
  cluster: ['cluster', 'k-means', 'kmeans'],
  line: ['linear regression', 'regression line'],
  grid: ['convolution', 'kernel', 'pixel'],
  img: ['image'],
  class: ['classification', 'classifier'],
  learn: ['gradient descent', 'learning rate'],
  over: ['overfitting', 'underfitting'],
  edge: ['edge detection'],
  boxes: ['bounding box', 'object detection'],
  sheet: ['confusion matrix'],
};

export function sketchFor(concept: string): string | null {
  const name = concept.toLowerCase();
  const found = Object.entries(SKETCH_WORDS).find(([, words]) => words.some((w) => name.includes(w)));
  return found ? SKETCHES[`./art/sketches/${found[0]}.svg`] ?? null : null;
}
