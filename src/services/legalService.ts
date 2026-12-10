import { apiClient } from "@/services/api";
import {
  ApiResponse,
  LegalBundleData,
  LegalDocType,
  LegalDocumentData,
} from "@/types";

export const legalService = {
  getActiveBundle: async (): Promise<LegalBundleData> => {
    const res = await apiClient.get<ApiResponse<LegalBundleData>>("/legal/active");
    return res.data.data;
  },

  getActiveDocument: async (docType: LegalDocType): Promise<LegalDocumentData> => {
    const res = await apiClient.get<ApiResponse<LegalDocumentData>>(
      `/legal/${docType}`
    );
    return res.data.data;
  },

  recordConsent: async (docType: LegalDocType, version: string) => {
    const res = await apiClient.post<
      ApiResponse<{ doc_type: LegalDocType; acceptedVersion: string; acceptedAt: string }>
    >("/legal/consent", { doc_type: docType, version });
    return res.data;
  },
};
