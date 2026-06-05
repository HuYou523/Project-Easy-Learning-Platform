package com.example.easy_study_demo.filter;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 全局 JSON 请求体 Markdown 代码块清洗过滤器。
 * <p>
 * <b>问题</b>：大模型有时会将 JSON 响应包裹在 Markdown 代码块中输出，例如：
 * <pre>{@code
 * ```json
 * {
 *   "status": "success"
 * }
 * ```
 * }</pre>
 * 导致 Jackson 反序列化抛出 {@code JsonParseException}。
 * <p>
 * <b>解决方案</b>：在请求到达 {@code @RequestBody} 处理之前拦截请求体，
 * 使用正则剥离可能的 Markdown 代码块外壳（```json ... ``` / ``` ... ```），
 * 只保留纯净的 JSON 字符串。
 * <p>
 * <b>设计要点</b>：
 * <ul>
 *   <li>使用 {@link CachedBodyHttpServletRequestWrapper} 解决 InputStream read-once 问题</li>
 *   <li>仅对 {@code Content-Type: application/json} 的 POST/PUT/PATCH 请求执行清洗</li>
 *   <li>如果请求体不包含 Markdown 代码块标记，零侵入通过</li>
 *   <li>清洗后的请求体被重新包装，下游 {@code HttpMessageConverter} 无感知</li>
 * </ul>
 *
 * @author Developer
 * @since 2026-06-03
 */
@Component
@Order(Ordered.HIGHEST_PRECEDENCE + 10)
public class JsonSanitizerFilter extends OncePerRequestFilter {

    private static final Logger log = LoggerFactory.getLogger(JsonSanitizerFilter.class);

    /**
     * 匹配 Markdown JSON/纯文本 代码块外壳的正则。
     * <p>
     * (?s)   — 开启 DOTALL 模式，使 . 匹配换行符
     * ^\s*   — 行首可能的空白
     * (?:json)? — 可选的 "json" 语言标识
     * \s*    — 语言标识后的空白
     * \n?    — 可选的换行
     * (.*?)  — 非贪婪捕获实际 JSON 内容
     * \s*    — 内容后的空白
     * ```    — 结束标记
     * \s*$   — 行尾可能的空白
     */
    private static final Pattern MARKDOWN_CODE_BLOCK_PATTERN = Pattern.compile(
            "(?s)^\\s*```(?:json)?\\s*\\n?(.*?)\\n?\\s*```\\s*$"
    );

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain filterChain)
            throws ServletException, IOException {

        // ── 只处理 JSON 请求体的 POST/PUT/PATCH ──
        String contentType = request.getContentType();
        String method = request.getMethod();
        boolean isJsonBody = (contentType != null
                && contentType.toLowerCase().startsWith("application/json"));
        boolean isWriteMethod = "POST".equalsIgnoreCase(method)
                || "PUT".equalsIgnoreCase(method)
                || "PATCH".equalsIgnoreCase(method);

        if (!isJsonBody || !isWriteMethod) {
            filterChain.doFilter(request, response);
            return;
        }

        // ── 包装请求以支持多次读取 ──
        CachedBodyHttpServletRequestWrapper wrappedRequest =
                new CachedBodyHttpServletRequestWrapper(request);

        // ── 读取原始请求体 ──
        byte[] originalBody = wrappedRequest.getInputStream().readAllBytes();
        if (originalBody == null || originalBody.length == 0) {
            filterChain.doFilter(wrappedRequest, response);
            return;
        }

        String bodyStr = new String(originalBody, StandardCharsets.UTF_8);

        // ── 正则剥离 Markdown 代码块外壳 ──
        Matcher matcher = MARKDOWN_CODE_BLOCK_PATTERN.matcher(bodyStr);
        if (matcher.matches()) {
            String cleanedJson = matcher.group(1).trim();
            log.warn(
                    "[JsonSanitizer] 检测到 Markdown 代码块包裹，已剥离并清洗为纯净 JSON. "
                            + "原始长度={}, 清洗后长度={}",
                    bodyStr.length(), cleanedJson.length()
            );
            wrappedRequest.setCachedBody(cleanedJson.getBytes(StandardCharsets.UTF_8));
        }

        // ── 向下游传递清洗后的请求 ──
        filterChain.doFilter(wrappedRequest, response);
    }
}
