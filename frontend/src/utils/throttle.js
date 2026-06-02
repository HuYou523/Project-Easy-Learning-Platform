export function throttle(fn, wait, options = {}) {
  let timer = null
  let lastArgs = null
  let lastThis = null
  let leading = options.leading !== false
  let trailing = options.trailing !== false

  function invoke() {
    if (lastArgs) {
      fn.apply(lastThis, lastArgs)
      lastArgs = null
      lastThis = null
      timer = setTimeout(onTrailing, wait)
    } else {
      timer = null
    }
  }

  function onTrailing() {
    if (trailing && lastArgs) {
      fn.apply(lastThis, lastArgs)
      lastArgs = null
      lastThis = null
    }
    timer = null
  }

  function throttled(...args) {
    lastArgs = args
    lastThis = this

    if (!timer) {
      if (leading) {
        fn.apply(lastThis, lastArgs)
        lastArgs = null
        lastThis = null
      }
      timer = setTimeout(invoke, wait)
    }
  }

  throttled.cancel = () => {
    if (timer) {
      clearTimeout(timer)
      timer = null
    }
    lastArgs = null
    lastThis = null
  }

  return throttled
}
