(function () {
    if (typeof window.interceptedTwitterData === 'undefined') {
        window.interceptedTwitterData = [];
    }

    // ==========================================
    // 1. ENDPOINT PARSERS
    // ==========================================
    const parsers = [
        {
            test: (url) => url.includes('SearchTimeline?'),
            extract: (json) => {
                const instructions = json?.data?.search_by_raw_query?.search_timeline?.timeline?.instructions || [];
                return instructions
                    .filter(i => i.type === 'TimelineAddEntries')
                    .flatMap(i => i.entries || []);
            }
        },
        {
            test: (url) => url.includes('SearchByRawQuery?'),
            extract: (json) => {
                const instructions = json?.data?.search_by_raw_query?.search_timeline?.timeline?.instructions || [];
                return instructions
                    .filter(i => i.__typename === 'TimelineAddEntries')
                    .flatMap(i => i.entries || []);
            }
        },
        {
            test: (url) => url.includes('TweetResultByRestId?'),
            extract: (json) => {
                const instructions = json?.data?.tweet_result_by_rest_id?.search_timeline?.timeline?.instructions || [];
                return instructions
                    .filter(i => i.__typename === 'TimelineAddEntries')
                    .flatMap(i => i.entries || []);
            }
        },
        {
            test: (url) => url.includes('UserMedia?'),
            extract: (json) => {
                const instructions = json?.data?.user?.result?.timeline?.timeline?.instructions || [];
                return instructions
                    .filter(i => i.type === 'TimelineAddToModule')
                    .flatMap(i => i.moduleItems || []);
            }
        },
        {
            test: (url) => url.includes('TweetDetail?'),
            extract: (json) => {
                const instructions = json?.data?.threaded_conversation_with_injections_v2?.instructions || [];
                return instructions
                    .filter(i => i.type === 'TimelineAddEntries')
                    .flatMap(i => i.entries || []);
            }
        },
        {
            test: (url) => url.includes('UserTweets?'),
            extract: (json) => {
                const instructions = json?.data?.user?.result?.timeline_v2?.timeline?.instructions || [];
                return instructions
                    .filter(i => i.type === 'TimelineAddEntries')
                    .flatMap(i => i.entries || []);
            }
        }
    ];

    // Core processing function (accepts either a JSON string OR an Object)
    function processResponse(url, rawPayload) {
        if (!rawPayload) return;

        for (const endpoint of parsers) {
            if (endpoint.test(url)) {
                try {
                    let json = rawPayload;
                    // If it's a string, parse it. If it's already an object, use it directly.
                    if (typeof rawPayload === 'string') {
                        json = JSON.parse(rawPayload);
                    }

                    const entries = endpoint.extract(json);

                    if (entries && entries.length > 0) {
                        window.interceptedTwitterData = window.interceptedTwitterData.concat(entries);
                        console.log(`[Intercepted] ${url.split('?')[0]} -> Added ${entries.length} items (Total: ${window.interceptedTwitterData.length})`);
                    }
                    else
                    {
                        console.log('Fialed to find entries')
                    }
                } catch (err) {
                    console.error(`[Intercept Error] Failed processing ${url}:`, err);
                }
                break;
            }
        }
    }

    // ==========================================
    // 2. HOOK XMLHTTPREQUEST (XHR) - SAFE VERSION
    // ==========================================
    const originalOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
        this.addEventListener('load', function () {
            try {
                let payload = null;

                // Safely read response depending on responseType
                if (this.responseType === '' || this.responseType === 'text') {
                    payload = this.responseText;
                } else if (this.responseType === 'json') {
                    payload = this.response; // Already a JavaScript object
                }

                if (payload) {
                    processResponse(url, payload);
                }
            } catch (e) {
                // Ignore binary/blob payloads that aren't API calls
            }
        });
        return originalOpen.apply(this, arguments);
    };

    // ==========================================
    // 3. HOOK FETCH API
    // ==========================================
    const originalFetch = window.fetch;
    window.fetch = async function (...args) {
        const response = await originalFetch.apply(this, args);

        try {
            const url = typeof args[0] === 'string' ? args[0] : args[0]?.url || '';
            const clone = response.clone();
            clone.text().then(text => {
                processResponse(url, text);
            }).catch(() => {});
        } catch (e) {
            console.error('[Fetch Intercept Error]:', e);
        }

        return response;
    };

    console.log("Safe Universal Twitter Hook (XHR + Fetch) activated.");
})();