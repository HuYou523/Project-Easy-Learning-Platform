package com.example.easy_study_demo.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.context.annotation.Configuration;

import java.nio.file.Path;
import java.nio.file.Paths;

@Data
@Configuration
@ConfigurationProperties(prefix = "project.storage")
public class ProjectStorageConfig {

    private String basePath = "./storage/projects";

    private Long maxSizeMb = 50L;

    private String tempPath = "./storage/temp";

    public String getProjectPath(Long projectId) {
        return Paths.get(basePath, projectId.toString()).toString();
    }

    public String getSourcePath(Long projectId) {
        return Paths.get(basePath, projectId.toString(), "source").toString();
    }

    public String getParsedPath(Long projectId) {
        return Paths.get(basePath, projectId.toString(), "parsed").toString();
    }

    public String getTempPath() {
        return tempPath;
    }

    public long getMaxSizeBytes() {
        return maxSizeMb * 1024 * 1024;
    }
}
