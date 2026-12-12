/**
 * While the demo shows only the Institutional sandbox, every other page is hidden: the
 * ranked lists, the graph of Awards, search and the Tender, Buyer and Supplier pages. Every
 * address then opens the sandbox. A build with VITE_ARGOS_ALL_PAGES=1 shows them all again;
 * the browser tests run on one.
 */
export const SANDBOX_ONLY = import.meta.env.VITE_ARGOS_ALL_PAGES !== '1'
