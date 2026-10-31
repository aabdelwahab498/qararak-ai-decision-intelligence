import { ApiError } from "./client";
import type { StrategicAssessment } from "@/types/domain";

/** Intentionally no HTTP call: configuring the generic service URL does not verify this module. */
export const strategicApi = {
  saveAssessment: async (_assessment: StrategicAssessment): Promise<StrategicAssessment> => {
    throw new ApiError("not_configured", "Strategic assessment persistence and permissions have not been verified.");
  },
};