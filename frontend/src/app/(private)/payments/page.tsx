import { PaymentsPage } from "@/features/payments/payments-page";
export default async function Page({ searchParams }: { searchParams: Promise<{ client_id?: string }> }) { const params = await searchParams; return <PaymentsPage initialClientId={params.client_id} />; }
