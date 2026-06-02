package com.example.easy_study_demo.client;

import com.example.easy_study_demo.common.ResultCode;
import com.example.easy_study_demo.common.exception.AiServiceException;
import com.example.easy_study_demo.dto.ai.AiParseRequest;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.*;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestTemplate;

import java.util.Map;

@Slf4j
@Component
public class AiEngineClient {

    private final RestTemplate restTemplate;
    private final ObjectMapper objectMapper;

    @Value("${ai.engine.base-url}")
    private String baseUrl;

    public AiEngineClient() {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(5_000);
        factory.setReadTimeout(15_000);
        this.restTemplate = new RestTemplate(factory);
        this.objectMapper = new ObjectMapper();
    }

    public String submitAnalyzeTask(String repoUrl, String projectId, String action) {
        String url = baseUrl + "/api/v1/projects/analyze";
        log.info("[AiEngineClient] 提交分析任务, url={}, repoUrl={}, projectId={}, action={}", url, repoUrl, projectId, action);

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);

            AiParseRequest request = AiParseRequest.builder()
                    .projectPath(repoUrl)
                    .projectId(projectId)
                    .action(action != null ? action : "new")
                    .build();

            HttpEntity<AiParseRequest> entity = new HttpEntity<>(request, headers);

            ResponseEntity<String> response = restTemplate.exchange(
                    url, HttpMethod.POST, entity, String.class);

            log.info("[AiEngineClient] AI引擎响应状态: {}", response.getStatusCode());
            log.info("[AiEngineClient] AI引擎响应体: {}", response.getBody());

            if (response.getStatusCode().is2xxSuccessful() && response.getBody() != null) {
                JsonNode root = objectMapper.readTree(response.getBody());
                String taskId = root.has("task_id") ? root.get("task_id").asText() : null;

                if (taskId != null && !taskId.isEmpty()) {
                    log.info("[AiEngineClient] 成功获取 task_id: {}", taskId);
                    return taskId;
                } else {
                    log.error("[AiEngineClient] AI引擎响应中未找到 task_id, body={}", response.getBody());
                    throw new AiServiceException("AI引擎响应中未找到task_id");
                }
            } else {
                log.error("[AiEngineClient] AI引擎调用失败, status={}, body={}",
                        response.getStatusCode(), response.getBody());
                throw new AiServiceException("AI引擎调用失败: HTTP " + response.getStatusCode());
            }

        } catch (AiServiceException e) {
            throw e;
        } catch (RestClientException e) {
            log.error("[AiEngineClient] 调用AI引擎网络异常, url={}", url, e);
            throw new AiServiceException(ResultCode.AI_TIMEOUT_ERROR, "AI引擎网络调用失败: " + e.getMessage());
        } catch (Exception e) {
            log.error("[AiEngineClient] 调用AI引擎异常, url={}", url, e);
            throw new AiServiceException("AI引擎调用异常: " + e.getMessage());
        }
    }

    public Map<String, Object> queryTaskProgress(String pythonTaskId) {
        String url = baseUrl + "/api/v1/projects/tasks/" + pythonTaskId;
        log.debug("[AiEngineClient] 查询任务进度, url={}", url);

        try {
            HttpHeaders headers = new HttpHeaders();
            headers.setContentType(MediaType.APPLICATION_JSON);
            HttpEntity<Void> entity = new HttpEntity<>(headers);

            ResponseEntity<String> response = restTemplate.exchange(
                    url, HttpMethod.GET, entity, String.class);

            if (response.getStatusCode().is2xxSuccessful() && response.getBody() != null) {
                JsonNode root = objectMapper.readTree(response.getBody());
                JsonNode data = root.has("data") ? root.get("data") : root;

                return Map.of(
                        "task_id", data.has("task_id") ? data.get("task_id").asText() : "",
                        "status", data.has("status") ? data.get("status").asText() : "UNKNOWN",
                        "progress", data.has("progress") ? data.get("progress").asInt() : 0,
                        "message", data.has("message") ? data.get("message").asText() : "",
                        "error", data.has("error") && !data.get("error").isNull() ? data.get("error").asText() : "",
                        "output_dir", data.has("output_dir") && !data.get("output_dir").isNull() ? data.get("output_dir").asText() : "",
                        "elapsed_seconds", data.has("elapsed_seconds") && !data.get("elapsed_seconds").isNull() ? data.get("elapsed_seconds").asDouble() : 0.0
                );
            } else {
                log.warn("[AiEngineClient] 查询进度非2xx, status={}", response.getStatusCode());
                return Map.of(
                        "task_id", pythonTaskId,
                        "status", "UNKNOWN",
                        "progress", 0,
                        "message", "无法获取进度",
                        "error", "",
                        "output_dir", "",
                        "elapsed_seconds", 0.0
                );
            }
        } catch (RestClientException e) {
            log.warn("[AiEngineClient] 查询进度网络异常: {}", e.getMessage());
            return Map.of(
                    "task_id", pythonTaskId,
                    "status", "UNKNOWN",
                    "progress", 0,
                    "message", "AI引擎连接失败",
                    "error", e.getMessage(),
                    "output_dir", "",
                    "elapsed_seconds", 0.0
            );
        } catch (Exception e) {
            log.warn("[AiEngineClient] 查询进度异常: {}", e.getMessage());
            return Map.of(
                    "task_id", pythonTaskId,
                    "status", "UNKNOWN",
                    "progress", 0,
                    "message", "查询异常",
                    "error", e.getMessage(),
                    "output_dir", "",
                    "elapsed_seconds", 0.0
            );
        }
    }
}
