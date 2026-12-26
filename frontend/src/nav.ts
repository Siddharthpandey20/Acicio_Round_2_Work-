/** Where the operator last was in the queue, so a shipment page leads back to the same list. */
let last = '/queue'
export const queuePlace = { get: () => last, set: (search: string) => void (last = `/queue${search ? `?${search}` : ''}`) }
