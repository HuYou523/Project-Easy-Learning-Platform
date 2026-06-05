package com.example.easy_study_demo.filter;

import jakarta.servlet.ReadListener;
import jakarta.servlet.ServletInputStream;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;

import java.io.*;
import java.nio.charset.StandardCharsets;

/**
 * 缓存请求体的 HttpServletRequestWrapper。
 * <p>
 * Spring 的过滤器链中，HttpServletRequest 的 InputStream 只能被读取一次。
 * 本包装器在第一次读取时缓存整个请求体到字节数组，后续多次调用 {@link #getInputStream()}
 * 或 {@link #getReader()} 均从缓存读取，不会因为 read once 问题导致后续
 * {@code HttpMessageConverter}（Jackson）反序列化失败。
 * </p>
 *
 * @author Developer
 * @since 2026-06-03
 */
public class CachedBodyHttpServletRequestWrapper extends HttpServletRequestWrapper {

    private byte[] cachedBody;

    /**
     * 构造时立即读取并缓存原始请求体。
     *
     * @param request 原始 HttpServletRequest
     * @throws IOException 读取输入流失败时抛出
     */
    public CachedBodyHttpServletRequestWrapper(HttpServletRequest request) throws IOException {
        super(request);
        try (ServletInputStream inputStream = request.getInputStream();
             ByteArrayOutputStream baos = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int bytesRead;
            while ((bytesRead = inputStream.read(buffer)) != -1) {
                baos.write(buffer, 0, bytesRead);
            }
            this.cachedBody = baos.toByteArray();
        }
    }

    /**
     * 缓存体后，调用者可以通过本方法替换或修改已缓存的内容。
     *
     * @param modifiedBody 修改后的字节数组
     */
    public void setCachedBody(byte[] modifiedBody) {
        this.cachedBody = modifiedBody;
    }

    @Override
    public ServletInputStream getInputStream() {
        return new CachedBodyServletInputStream(this.cachedBody);
    }

    @Override
    public BufferedReader getReader() {
        ByteArrayInputStream bais = new ByteArrayInputStream(this.cachedBody);
        return new BufferedReader(new InputStreamReader(bais, StandardCharsets.UTF_8));
    }

    /**
     * 基于字节数组的 ServletInputStream 实现，支持 mark/reset。
     */
    private static class CachedBodyServletInputStream extends ServletInputStream {

        private final ByteArrayInputStream bais;

        public CachedBodyServletInputStream(byte[] cachedBody) {
            this.bais = new ByteArrayInputStream(cachedBody);
        }

        @Override
        public int read() {
            return bais.read();
        }

        @Override
        public int read(byte[] b, int off, int len) {
            return bais.read(b, off, len);
        }

        @Override
        public boolean isFinished() {
            return bais.available() == 0;
        }

        @Override
        public boolean isReady() {
            return true;
        }

        @Override
        public void setReadListener(ReadListener listener) {
            // 非阻塞模式下使用，这里保持空实现
        }
    }
}
