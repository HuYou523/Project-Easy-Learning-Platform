package com.example.easy_study_demo.utils;

import lombok.extern.slf4j.Slf4j;
import org.eclipse.jgit.api.Git;
import org.eclipse.jgit.api.errors.GitAPIException;
import org.eclipse.jgit.lib.ObjectId;
import org.eclipse.jgit.lib.Ref;
import org.eclipse.jgit.lib.Repository;
import org.springframework.stereotype.Component;

import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

@Slf4j
@Component
public class GitUtils {

    public String cloneRepository(String githubUrl, String targetPath, String branch) {
        Path path = Paths.get(targetPath);
        try {
            Files.createDirectories(path);
            log.info("开始克隆仓库: {} 到 {}", githubUrl, targetPath);

            Git.cloneRepository()
                    .setURI(githubUrl)
                    .setDirectory(path.toFile())
                    .setBranch(branch)
                    .call()
                    .close();

            log.info("仓库克隆成功: {}", targetPath);
            return targetPath;
        } catch (GitAPIException e) {
            log.error("Git克隆失败: {}", e.getMessage());
            deleteDirectory(path.toFile());
            throw new RuntimeException("Git克隆失败: " + e.getMessage(), e);
        } catch (Exception e) {
            log.error("克隆仓库时发生错误: {}", e.getMessage());
            deleteDirectory(path.toFile());
            throw new RuntimeException("克隆仓库失败: " + e.getMessage(), e);
        }
    }

    public String getLatestCommitSha(String githubUrl, String branch) {
        log.info("获取仓库最新 Commit SHA: {}, branch={}", githubUrl, branch);
        try {
            Git.cloneRepository()
                    .setURI(githubUrl)
                    .setDirectory(File.createTempFile("git_temp_", "").getParentFile())
                    .setBranch(branch)
                    .setNoCheckout(true)
                    .call()
                    .close();
            return null;
        } catch (Exception e) {
            log.warn("通过克隆获取 Commit SHA 失败，尝试 ls-remote: {}", e.getMessage());
        }

        try {
            Iterable<Ref> refs = Git.lsRemoteRepository()
                    .setRemote(githubUrl)
                    .setHeads(true)
                    .call();

            String targetRef = "refs/heads/" + branch;
            for (Ref ref : refs) {
                if (targetRef.equals(ref.getName())) {
                    ObjectId objectId = ref.getObjectId();
                    String sha = objectId != null ? objectId.getName() : null;
                    log.info("获取到 Commit SHA: {} for branch: {}", sha, branch);
                    return sha;
                }
            }

            log.warn("未找到分支: {} 的引用", branch);
            return null;
        } catch (Exception e) {
            log.error("获取 Commit SHA 失败: {}", e.getMessage());
            return null;
        }
    }

    public String extractProjectName(String githubUrl) {
        if (githubUrl == null || githubUrl.isEmpty()) {
            return "unknown-project";
        }
        String normalizedUrl = githubUrl.replaceAll("/$", "");
        int lastSlashIndex = normalizedUrl.lastIndexOf('/');
        if (lastSlashIndex == -1) {
            return "unknown-project";
        }
        String name = normalizedUrl.substring(lastSlashIndex + 1);
        if (name.endsWith(".git")) {
            name = name.substring(0, name.length() - 4);
        }
        return name;
    }

    private void deleteDirectory(File directory) {
        if (directory == null || !directory.exists()) {
            return;
        }
        File[] files = directory.listFiles();
        if (files != null) {
            for (File file : files) {
                if (file.isDirectory()) {
                    deleteDirectory(file);
                } else {
                    file.delete();
                }
            }
        }
        directory.delete();
    }
}
