-- Applied to PRIVI Cinema; preserves the OR semantics of the original policies.
alter policy "Customer reads own requests" on public.privi_payment_requests
using (customer_id = (select auth.uid()) or (select privi_private.is_owner()));
drop policy "Founder reviews requests" on public.privi_payment_requests;
alter policy "Customer reads own requests" on public.privi_payment_requests rename to "Customer or founder reads requests";
