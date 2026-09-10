import dayjs from 'dayjs'

// Offset between server time and local clock, in milliseconds.
// Positive means the local clock is behind the server.
let serverOffsetMs = 0

export function setServerOffset(serverTimeMs) {
  if (typeof serverTimeMs === 'number') {
    serverOffsetMs = serverTimeMs - Date.now()
  }
}

export function getServerOffsetMs() {
  return serverOffsetMs
}

export function now() {
  return dayjs(Date.now() + serverOffsetMs)
}
