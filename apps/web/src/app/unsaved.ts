import { createStore } from "zustand/vanilla";

export const unsavedStore = createStore<{ forms: Set<string> }>(() => ({
  forms: new Set(),
}));
export function markUnsaved(identity: string, dirty: boolean) {
  const forms = new Set(unsavedStore.getState().forms);
  if (dirty) forms.add(identity);
  else forms.delete(identity);
  unsavedStore.setState({ forms });
}
