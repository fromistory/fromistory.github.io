(function () {
    // ==========================================
    // 0. GLOBAL STORE
    // ==========================================
    if (typeof window.interceptedTwitterData === 'undefined') {
        window.interceptedTwitterData = [];
    }

    // ==========================================
    // 1. ENDPOINT PARSERS (For API Calls)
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

    function processResponse(url, rawPayload) {
        if (!rawPayload) return;

        for (const endpoint of parsers) {
            if (endpoint.test(url)) {
                try {
                    let json = rawPayload;
                    if (typeof rawPayload === 'string') {
                        json = JSON.parse(rawPayload);
                    }

                    const entries = endpoint.extract(json);

                    if (entries && entries.length > 0) {
                        window.interceptedTwitterData = window.interceptedTwitterData.concat(entries);
                        console.log(`[Intercepted API] ${url.split('?')[0]} -> Added ${entries.length} items (Total: ${window.interceptedTwitterData.length})`);
                    } else {
                        console.log(`[Intercepted API] Failed to find entries in ${url.split('?')[0]}`);
                    }
                } catch (err) {
                    console.error(`[Intercept Error] Failed processing ${url}:`, err);
                }
                break;
            }
        }
    }

    // ==========================================
    // 2. HOOK XMLHTTPREQUEST (XHR)
    // ==========================================
    const originalOpen = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function (method, url) {
        this.addEventListener('load', function () {
            try {
                let payload = null;
                if (this.responseType === '' || this.responseType === 'text') {
                    payload = this.responseText;
                } else if (this.responseType === 'json') {
                    payload = this.response;
                }

                if (payload) {
                    processResponse(url, payload);
                }
            } catch (e) {
                // Ignore binary/blob payloads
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

    console.log("[Twitter Interceptor] Hooks registered (Fetch + XHR). Checking initial document...");

    // ==========================================
    // 4. EXTRACT FROM INITIAL HTML DOCUMENT
    // ==========================================
    (async () => {
        try {
            window.interceptedTwitterData = [];

            // Using originalFetch to avoid re-triggering our own fetch hook
            const response = await originalFetch(location.href, { credentials: "same-origin" });
            const html = await response.text();

            const results = [];
            // const marker = 'kind:"Result.Ok",value:';
            const marker = 'kind:0,value:';
            let pos = 0;

            while ((pos = html.indexOf(marker, pos)) !== -1) {
                pos += marker.length;

                const start = html.indexOf('"', pos);
                if (start === -1) break;

                let end = start + 1;

                while (end < html.length) {
                    if (html[end] === "\\") {
                        end += 2;
                        continue;
                    }
                    if (html[end] === '"') break;
                    end++;
                }

                if (end >= html.length) break;

                try {
                    const jsonString = JSON.parse(html.slice(start, end + 1));
                    results.push(JSON.parse(jsonString));
                    // console.log(`[Initial HTML] ${jsonString}`);
                } catch (error) {
                    // Suppress individual chunk parse errors
                }

                pos = end + 1;
            }

            if (results.length === 0) {
                console.log("[Initial HTML] No embedded SSR tweet data found (SPA navigation or search). Waiting for API calls...");
                return;
            }

            // Recursively locate all tweet objects
            const tweets = new Map();

            function findTweets(obj) {
                if (!obj || typeof obj !== "object") return;

                if (
                    (obj.__typename === "Tweet" || obj.__isTweetResult === "Tweet") &&
                    obj.rest_id
                ) {
                    tweets.set(obj.rest_id, obj);
                }

                if (Array.isArray(obj)) {
                    obj.forEach(findTweets);
                } else {
                    Object.values(obj).forEach(findTweets);
                }
            }

            results.forEach(findTweets);

            // Format extracted tweets
            const foundTweets = [...tweets.values()].map(tweet => {
                const user = tweet.core?.user_results?.result;

                return {
                    id: tweet.rest_id,
                    username: user?.core?.screen_name,
                    author: user?.core?.name,
                    text: tweet.details?.full_text,
                    likes: tweet.counts?.favorite_count,
                    replies: tweet.counts?.reply_count,
                    retweets: tweet.counts?.retweet_count,
                    created_at: tweet.details?.created_at_ms
                        ? new Date(tweet.details.created_at_ms).toISOString()
                        : undefined,
                    raw: tweet
                };
            });

            if (foundTweets.length > 0) {
                window.interceptedTwitterData = window.interceptedTwitterData.concat(foundTweets);
                console.log(`[Initial HTML] Added ${foundTweets.length} tweets to interceptedTwitterData (Total: ${window.interceptedTwitterData.length})`);
                console.table(foundTweets.map(({ raw, ...tweet }) => tweet));
            } else {
                console.log("[Initial HTML] Embedded data found, but no tweet entities detected.");
            }
        } catch (error) {
            console.warn("[Initial HTML] Could not extract from document:", error);
        }
    })();
})();