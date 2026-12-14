import { request } from "@/lib/api";
import type { ApiList } from "@/types/domain";

const q = (values: Record<string, string | number | null | undefined>) => {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== null && value !== "") params.set(key, String(value)); });
  return params.size ? `?${params}` : "";
};
// These endpoints use DRF `fields = "__all__"` serializers with different nested shapes.
// Keep the untyped boundary here; feature code narrows/display-formats API values.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Row = Record<string, any> & { id: string };
const list = (path: string, params: Record<string, string | number | null | undefined> = {}, signal?: AbortSignal) => request<ApiList<Row>>(`${path}${q(params)}`, { signal });
const create = (path: string, body: unknown) => request<Row>(path, { method: "POST", body: JSON.stringify(body) });
const action = (path: string, body: unknown = {}) => request<Row>(path, { method: "POST", body: JSON.stringify(body) });
export const operationsApi = {
  categories: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/categories/", params, signal),
  createCategory: (body: unknown) => create("/api/inventory/categories/", body),
  updateCategory: (id: string, body: unknown) => request<Row>(`/api/inventory/categories/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  products: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/products/", params, signal),
  createProduct: (body: unknown) => create("/api/inventory/products/", body),
  updateProduct: (id: string, body: unknown) => request<Row>(`/api/inventory/products/${id}/`, { method: "PATCH", body: JSON.stringify(body) }),
  suppliers: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/suppliers/", params, signal),
  createSupplier: (body: unknown) => create("/api/inventory/suppliers/", body),
  purchaseOrders: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/purchase-orders/", params, signal),
  createPurchaseOrder: (body: unknown) => create("/api/inventory/purchase-orders/", body),
  purchaseAction: (id: string, actionName: "validate_order" | "receive", body: unknown = {}) => action(`/api/inventory/purchase-orders/${id}/${actionName}/`, body),
  stocks: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/stocks/", params, signal),
  movements: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/movements/", params, signal),
  transfers: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/transfers/", params, signal),
  createTransfer: (body: unknown) => create("/api/inventory/transfers/", body),
  transferAction: (id: string, actionName: "validate_transfer" | "receive") => action(`/api/inventory/transfers/${id}/${actionName}/`),
  inventories: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/inventory/inventories/", params, signal),
  createInventory: (body: unknown) => create("/api/inventory/inventories/", body),
  validateInventory: (id: string) => action(`/api/inventory/inventories/${id}/validate_inventory/`),
  sales: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/sales/sales/", params, signal),
  createSale: (body: unknown) => create("/api/sales/sales/", body),
  saleAction: (id: string, actionName: "finalize" | "confirm_payment", body: unknown = {}) => action(`/api/sales/sales/${id}/${actionName}/`, body),
  returns: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/sales/returns/", params, signal),
  createReturn: (body: unknown) => create("/api/sales/returns/", body),
  approveReturn: (id: string, body: unknown = {}) => action(`/api/sales/returns/${id}/approve/`, body),
  salesReport: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => request<Row>(`/api/sales/reports/${q(params)}`, { signal }),
  notifications: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/notifications/notifications/", params, signal),
  deliveries: (params: Record<string, string | number | null | undefined>, signal?: AbortSignal) => list("/api/notifications/deliveries/", params, signal),
  retryDelivery: (id: string) => action(`/api/notifications/deliveries/${id}/retry/`),
  markRead: (id: string) => action(`/api/notifications/notifications/${id}/read/`),
  valuation: (establishmentId: string, signal?: AbortSignal) => request<Row>(`/api/inventory/stocks/valuation/${q({ establishment_id: establishmentId })}`, { signal }),
  stockAlerts: (establishmentId: string, signal?: AbortSignal) => request<{ results: Row[] }>(`/api/inventory/stocks/alerts/${q({ establishment_id: establishmentId })}`, { signal }),
};
