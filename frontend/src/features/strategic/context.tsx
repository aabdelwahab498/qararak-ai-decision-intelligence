import { createContext, useContext, useState, type ReactNode } from "react";
import type { StrategicAssessment } from "@/types/domain";
import { newAssessment } from "./logic";
type WorkingState = {
  assessments: StrategicAssessment[];
  setAssessments: React.Dispatch<React.SetStateAction<StrategicAssessment[]>>;
  selected: string;
  setSelected: React.Dispatch<React.SetStateAction<string>>;
};
const Context = createContext<WorkingState | null>(null);
export function StrategicProvider({ children }: { children: ReactNode }) {
  const [assessments, setAssessments] = useState<StrategicAssessment[]>(() => [newAssessment("working-1")]);
  const [selected, setSelected] = useState("working-1");
  return <Context.Provider value={{ assessments, setAssessments, selected, setSelected }}>{children}</Context.Provider>;
}
export function useStrategicDrafts() {
  const value = useContext(Context);
  if (!value) throw new Error("StrategicProvider is required");
  return value;
}