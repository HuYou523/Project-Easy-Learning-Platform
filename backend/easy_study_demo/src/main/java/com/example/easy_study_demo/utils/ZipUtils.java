package com.example.easy_study_demo.utils;

import lombok.extern.slf4j.Slf4j;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.multipart.MultipartFile;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.Charset;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

@Slf4j
@Component
public class ZipUtils {

    private static final Logger log = LoggerFactory.getLogger(ZipUtils.class);

    public String extractZip(MultipartFile zipFile, String targetPath) {
        Path path = Paths.get(targetPath).toAbsolutePath().normalize();
        try {
            Files.createDirectories(path);
            log.info("========== 开始解压 ZIP 文件 ==========");
            log.info("目标路径：{}", path);
            log.info("ZIP 文件大小：{} bytes", zipFile.getSize());
            log.info("ZIP 文件名称：{}", zipFile.getOriginalFilename());
            log.info("ZIP 内容类型：{}", zipFile.getContentType());
            log.info("ZIP 是否为空：{}", zipFile.isEmpty());

            // 读取 ZIP 文件字节数组
            byte[] zipBytes = zipFile.getBytes();
            return extractZipFromBytes(zipBytes, path, targetPath);
        } catch (Exception e) {
            log.error("ZIP 解压失败：{}", e.getMessage(), e);
            throw new RuntimeException("ZIP 解压失败：" + e.getMessage(), e);
        }
    }

    public String extractZip(File zipFile, String targetPath) {
        Path path = Paths.get(targetPath).toAbsolutePath().normalize();
        try {
            Files.createDirectories(path);
            log.info("========== 开始解压 ZIP 文件 ==========");
            log.info("目标路径：{}", path);
            log.info("ZIP 文件路径：{}", zipFile.getAbsolutePath());
            log.info("ZIP 文件大小：{} bytes", zipFile.length());

            // 读取 ZIP 文件字节数组
            byte[] zipBytes = Files.readAllBytes(zipFile.toPath());
            return extractZipFromBytes(zipBytes, path, targetPath);
        } catch (Exception e) {
            log.error("ZIP 解压失败：{}", e.getMessage(), e);
            throw new RuntimeException("ZIP 解压失败：" + e.getMessage(), e);
        }
    }

    private String extractZipFromBytes(byte[] zipBytes, Path path, String targetPath) {
        try {

            if (zipBytes.length == 0) {
                log.error("错误：ZIP 文件字节数组为空！");
                throw new RuntimeException("ZIP 文件为空");
            }

            // 检查 ZIP 文件魔数（前 4 个字节应该是 0x504B0304）
            if (zipBytes.length >= 4) {
                log.info("ZIP 文件前 4 个字节：0x{} {} {} {} (十六进制)",
                        String.format("%02X", zipBytes[0]),
                        String.format("%02X", zipBytes[1]),
                        String.format("%02X", zipBytes[2]),
                        String.format("%02X", zipBytes[3]));

                // 检查文件格式
                String fileFormat = detectFileFormat(zipBytes);
                log.info("检测到文件格式：{}", fileFormat);

                // ZIP 文件应该以 PK (0x504B) 开头
                if (zipBytes[0] != 0x50 || zipBytes[1] != 0x4B) {
                    log.error("错误：文件不是有效的 ZIP 格式！应该以 PK 开头");
                    log.error("实际开头：{}{}", (char) zipBytes[0], (char) zipBytes[1]);

                    // 提供更友好的错误提示
                    String errorMessage = "文件格式错误！当前上传的是 " + fileFormat + " 格式，请上传 ZIP 格式的文件。";
                    if (fileFormat.equals("RAR")) {
                        errorMessage += "\n解决方法：请将 RAR 文件解压后重新压缩为 ZIP 格式。";
                    } else if (fileFormat.equals("7z")) {
                        errorMessage += "\n解决方法：请将 7z 文件解压后重新压缩为 ZIP 格式。";
                    }
                    throw new RuntimeException(errorMessage);
                }
                log.info("ZIP 文件格式验证通过（PK 开头）");
            }

            int fileCount = 0;
            int dirCount = 0;
            int skippedCount = 0;

            // 尝试使用不同字符集读取 ZIP 文件
            Charset[] charsets = { Charset.forName("GBK"), Charset.forName("UTF-8"), Charset.defaultCharset() };

            for (Charset charset : charsets) {
                log.info("尝试使用字符集：{}", charset.name());
                fileCount = 0;
                dirCount = 0;
                skippedCount = 0;

                try (ZipInputStream zipInputStream = new ZipInputStream(
                        new java.io.ByteArrayInputStream(zipBytes), charset)) {
                    ZipEntry entry;
                    int entryCount = 0;

                    while ((entry = zipInputStream.getNextEntry()) != null) {
                        entryCount++;
                        String entryName = entry.getName().replace("\\", "/");

                        // 跳过不需要的目录
                        if (shouldSkipEntry(entryName)) {
                            log.debug("跳过条目：{}", entryName);
                            skippedCount++;
                            zipInputStream.closeEntry();
                            continue;
                        }

                        Path entryPath = path.resolve(entryName).normalize();

                        log.debug("处理条目 [{}]：{}", entryCount, entryName);
                        log.debug("条目路径：{}", entryPath);
                        log.debug("目标路径：{}", path);
                        log.debug("是否以目标路径开头：{}", entryPath.startsWith(path));

                        if (!entryPath.startsWith(path)) {
                            log.error("Zip Slip 检查失败！");
                            log.error("条目名称：{}", entryName);
                            log.error("条目路径：{}", entryPath);
                            log.error("目标路径：{}", path);
                            throw new RuntimeException("发现非法的 ZIP 路径 (疑似 Zip Slip 攻击): " + entryName);
                        }

                        if (entry.isDirectory()) {
                            Files.createDirectories(entryPath);
                            dirCount++;
                            log.info("创建目录 [{}]：{}", entryCount, entryName);
                        } else {
                            if (entryPath.getParent() != null) {
                                Files.createDirectories(entryPath.getParent());
                            }
                            Files.copy(zipInputStream, entryPath, StandardCopyOption.REPLACE_EXISTING);
                            fileCount++;
                            log.info("解压文件 [{}]：{} (大小：{} bytes)", entryCount, entryName, entry.getSize());
                        }
                        zipInputStream.closeEntry();
                    }

                    if (fileCount > 0 || dirCount > 0) {
                        log.info("使用字符集 {} 成功解压", charset.name());
                        break;
                    }
                }
            }

            log.info("========== ZIP 解压完成 ==========");
            log.info("共解压 {} 个文件，{} 个目录，跳过 {} 个文件", fileCount, dirCount, skippedCount);
            log.info("解压路径：{}", targetPath);

            if (fileCount == 0 && dirCount == 0) {
                log.error("错误：ZIP 文件中没有任何文件或目录！");
                log.error("可能原因：");
                log.error("  1. ZIP 文件损坏");
                log.error("  2. ZIP 文件使用了不支持的压缩算法");
                log.error("  3. ZIP 文件是加密的");
                throw new RuntimeException("ZIP 文件为空或格式不正确");
            }

            return targetPath;
        } catch (Exception e) {
            log.error("ZIP 解压失败：{}", e.getMessage(), e);
            throw new RuntimeException("ZIP 解压失败：" + e.getMessage(), e);
        }
    }

    public String extractZipWithRootCheck(MultipartFile zipFile, String targetPath) {
        String tempPath = targetPath + "_temp";
        log.info("========== 开始处理 ZIP 文件 ==========");
        log.info("临时路径：{}", tempPath);
        log.info("目标路径：{}", targetPath);

        extractZip(zipFile, tempPath);
        return processExtractedDirectory(tempPath, targetPath);
    }

    public String extractZipWithRootCheck(File zipFile, String targetPath) {
        String tempPath = targetPath + "_temp";
        log.info("========== 开始处理 ZIP 文件 ==========");
        log.info("临时路径：{}", tempPath);
        log.info("目标路径：{}", targetPath);

        extractZip(zipFile, tempPath);
        return processExtractedDirectory(tempPath, targetPath);
    }

    private String processExtractedDirectory(String tempPath, String targetPath) {

        Path tempDir = Paths.get(tempPath);
        Path targetDir = Paths.get(targetPath);

        try {
            if (Files.exists(targetDir)) {
                log.info("目标目录已存在，删除旧目录：{}", targetPath);
                deleteDirectory(targetDir.toFile());
            }

            File[] files = tempDir.toFile().listFiles();
            log.info("临时目录内容：{} 个文件/目录", files != null ? files.length : 0);
            if (files != null) {
                for (File file : files) {
                    log.info("  - {} ({})", file.getName(), file.isDirectory() ? "目录" : "文件");
                }
            }

            if (files != null && files.length == 1 && files[0].isDirectory()) {
                log.info("检测到 ZIP 包含根目录文件夹，开始移动内容...");
                File innerDir = files[0];
                Files.createDirectories(targetDir);
                moveDirectoryContents(innerDir, targetDir.toFile());
                log.info("内容移动完成，删除临时目录：{}", tempPath);
                deleteDirectory(tempDir.toFile());
                log.info("========== ZIP 处理完成 ==========");
                log.info("最终路径：{}", targetPath);
                return targetPath;
            }

            log.info("ZIP 直接包含文件，重命名目录：{} -> {}", tempPath, targetPath);
            Files.move(tempDir, targetDir, StandardCopyOption.REPLACE_EXISTING);
            log.info("========== ZIP 处理完成 ==========");
            log.info("最终路径：{}", targetPath);
            return targetPath;
        } catch (IOException e) {
            log.error("处理 ZIP 根目录失败：{}", e.getMessage(), e);
            throw new RuntimeException("处理 ZIP 根目录失败：" + e.getMessage(), e);
        }
    }

    public String extractProjectName(MultipartFile zipFile) {
        String originalFilename = zipFile.getOriginalFilename();
        if (originalFilename == null || originalFilename.isEmpty()) {
            return "unknown-project";
        }
        if (originalFilename.toLowerCase().endsWith(".zip")) {
            return originalFilename.substring(0, originalFilename.length() - 4);
        }
        return originalFilename;
    }

    private void moveDirectoryContents(File source, File target) throws IOException {
        File[] files = source.listFiles();
        if (files == null || files.length == 0) {
            log.info("源目录为空或无法读取：{}", source.getAbsolutePath());
            return;
        }

        log.info("========== 开始移动目录内容 ==========");
        log.info("源目录：{}", source.getAbsolutePath());
        log.info("目标目录：{}", target.getAbsolutePath());
        log.info("需要移动 {} 个文件/目录", files.length);

        int movedFiles = 0;
        int movedDirs = 0;

        for (File file : files) {
            Path sourcePath = file.toPath();
            Path targetPath = Paths.get(target.getAbsolutePath(), file.getName());

            if (file.isDirectory()) {
                log.info("移动目录：{} -> {}", file.getName(), targetPath);
                // 递归移动目录：先创建目标目录，然后移动内容，最后删除源目录
                Files.createDirectories(targetPath);
                moveDirectoryContents(file, targetPath.toFile());
                // 移动完成后删除空的源目录
                Files.delete(sourcePath);
                movedDirs++;
                log.debug("删除源目录：{}", sourcePath);
            } else {
                log.info("移动文件：{} (大小：{} bytes)", file.getName(), file.length());
                Files.move(sourcePath, targetPath, StandardCopyOption.REPLACE_EXISTING);
                movedFiles++;
            }
        }

        log.info("========== 目录内容移动完成 ==========");
        log.info("共移动 {} 个文件，{} 个目录", movedFiles, movedDirs);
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

    /**
     * 判断是否应该跳过该条目
     */
    private boolean shouldSkipEntry(String entryName) {
        // 跳过虚拟环境目录
        if (entryName.contains("venv/") || entryName.contains(".venv/") ||
                entryName.contains("env/") || entryName.contains(".env/")) {
            return true;
        }

        // 跳过 Node.js 依赖目录
        if (entryName.contains("node_modules/")) {
            return true;
        }

        // 跳过 Python 缓存目录
        if (entryName.contains("__pycache__/") || entryName.endsWith(".pyc")) {
            return true;
        }

        // 跳过 Git 目录
        if (entryName.contains(".git/")) {
            return true;
        }

        // 跳过 IDE 配置目录
        if (entryName.contains(".idea/") || entryName.contains(".vscode/")) {
            return true;
        }

        return false;
    }

    /**
     * 检测文件格式（通过魔数）
     */
    private String detectFileFormat(byte[] bytes) {
        if (bytes.length < 4) {
            return "未知格式";
        }

        // ZIP: 50 4B 03 04
        if (bytes[0] == 0x50 && bytes[1] == 0x4B) {
            return "ZIP";
        }

        // RAR: 52 61 72 21 (Rar!)
        if (bytes[0] == 0x52 && bytes[1] == 0x61 && bytes[2] == 0x72 && bytes[3] == 0x21) {
            return "RAR";
        }

        // 7z: 37 7A BC AF 27 1C
        if (bytes[0] == 0x37 && bytes[1] == 0x7A && bytes[2] == 0xBC && bytes[3] == 0xAF) {
            return "7z";
        }

        // TAR.GZ: 1F 8B
        if (bytes[0] == 0x1F && bytes[1] == 0x8B) {
            return "TAR.GZ";
        }

        // PDF: 25 50 44 46 (%PDF)
        if (bytes[0] == 0x25 && bytes[1] == 0x50 && bytes[2] == 0x44 && bytes[3] == 0x46) {
            return "PDF";
        }

        return "未知格式";
    }

    public String calculateMd5(MultipartFile file) {
        try {
            MessageDigest md = MessageDigest.getInstance("MD5");
            try (InputStream is = file.getInputStream()) {
                byte[] buffer = new byte[8192];
                int read;
                while ((read = is.read(buffer)) != -1) {
                    md.update(buffer, 0, read);
                }
            }
            byte[] digest = md.digest();
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) {
                sb.append(String.format("%02x", b));
            }
            return sb.toString();
        } catch (Exception e) {
            log.error("计算文件MD5失败", e);
            return null;
        }
    }
}