package com.example.easy_study_demo;

import lombok.extern.slf4j.Slf4j;
import org.junit.jupiter.api.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Stream;

import static org.junit.jupiter.api.Assertions.*;

@Slf4j
@TestMethodOrder(MethodOrderer.OrderAnnotation.class)
@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class DocumentFetchTest {

    private static final String PROJECT_SOURCE_PATH = "G:\\Ai_Project\\projectStudyHelper\\backend\\easy_study_demo\\storage\\projects\\19";
    private static final String PARSED_DIR = PROJECT_SOURCE_PATH + "\\parsed";
    private static final String TUTORIAL_MD = PARSED_DIR + "\\tutorial.md";

    @Test
    @Order(1)
    @DisplayName("测试1：验证项目源码目录存在")
    void testProjectSourceDirectoryExists() {
        Path projectPath = Paths.get(PROJECT_SOURCE_PATH);
        log.info("检查项目源码目录是否存在: {}", PROJECT_SOURCE_PATH);

        assertTrue(Files.exists(projectPath), "项目源码目录应存在");
        assertTrue(Files.isDirectory(projectPath), "项目源码路径应为目录");
        log.info("项目源码目录验证通过");
    }

    @Test
    @Order(2)
    @DisplayName("测试2：验证AI生成的文档文件存在")
    void testGeneratedDocumentExists() {
        Path tutorialPath = Paths.get(TUTORIAL_MD);
        log.info("检查AI生成的文档是否存在: {}", tutorialPath);

        assertTrue(Files.exists(tutorialPath), "AI生成的tutorial.md文档应存在");
        assertTrue(Files.isRegularFile(tutorialPath), "tutorial.md应为普通文件");
        log.info("AI生成文档文件验证通过");
    }

    @Test
    @Order(3)
    @DisplayName("测试3：读取AI生成的文档内容")
    void testReadGeneratedDocument() throws Exception {
        Path tutorialPath = Paths.get(TUTORIAL_MD);
        log.info("读取AI生成的文档内容: {}", tutorialPath);

        String content = Files.readString(tutorialPath);
        assertNotNull(content, "文档内容不应为空");
        assertTrue(content.length() > 0, "文档内容应有实际内容");
        assertTrue(content.contains("#"), "文档应包含Markdown标题");

        log.info("文档读取成功，内容长度: {} 字符", content.length());
        log.info("文档前500字符预览:\n{}", content.substring(0, Math.min(500, content.length())));
    }

    @Test
    @Order(4)
    @DisplayName("测试4：列出项目目录下所有生成的文档")
    void testListAllGeneratedDocuments() throws Exception {
        Path parsedPath = Paths.get(PARSED_DIR);
        log.info("列出项目解析目录下所有文件: {}", parsedPath);

        assertTrue(Files.exists(parsedPath), "parsed目录应存在");

        List<Path> files = new ArrayList<>();
        try (Stream<Path> walk = Files.walk(parsedPath)) {
            walk.filter(Files::isRegularFile).forEach(files::add);
        }

        assertFalse(files.isEmpty(), "parsed目录下应有文件");
        log.info("共找到 {} 个文件:", files.size());

        for (Path path : files) {
            long size = Files.size(path);
            log.info("  - {} ({} bytes)", parsedPath.relativize(path), size);
        }
    }

    @Test
    @Order(5)
    @DisplayName("测试5：验证文档内容完整性")
    void testDocumentContentIntegrity() throws Exception {
        Path tutorialPath = Paths.get(TUTORIAL_MD);
        String content = Files.readString(tutorialPath);

        log.info("验证文档内容完整性");

        assertTrue(content.contains("全局架构概览"), "文档应包含全局架构概览");
        assertTrue(content.contains("模块"), "文档应包含模块相关内容");
        assertTrue(content.contains("RAG"), "文档应包含RAG相关内容");
        assertTrue(content.contains("Agent"), "文档应包含Agent相关内容");

        String[] expectedChapters = {
                "第1章", "第2章", "第3章", "第4章", "第5章"
        };

        for (String chapter : expectedChapters) {
            assertTrue(content.contains(chapter), "文档应包含" + chapter);
        }

        log.info("文档内容完整性验证通过");
    }

    @Test
    @Order(6)
    @DisplayName("测试6：验证metadata.json文件")
    void testMetadataJsonExists() throws Exception {
        Path metadataPath = Paths.get(PARSED_DIR, "metadata.json");
        log.info("检查metadata.json是否存在: {}", metadataPath);

        assertTrue(Files.exists(metadataPath), "metadata.json应存在");

        String content = Files.readString(metadataPath);
        assertNotNull(content, "metadata.json内容不应为空");
        assertTrue(content.contains("projectId"), "metadata.json应包含projectId");

        log.info("metadata.json验证通过，内容: {}", content);
    }

    @Test
    @Order(7)
    @DisplayName("测试7：验证source目录下的模块文档")
    void testSourceModuleDocuments() throws Exception {
        Path sourcePath = Paths.get(PROJECT_SOURCE_PATH, "source");
        log.info("检查source目录下的模块文档: {}", sourcePath);

        assertTrue(Files.exists(sourcePath), "source目录应存在");

        String[] expectedMdFiles = { "agent.md", "model.md", "rag.md", "utils.md" };

        for (String mdFile : expectedMdFiles) {
            Path mdPath = sourcePath.resolve(mdFile);
            assertTrue(Files.exists(mdPath), "模块文档应存在: " + mdFile);
            long size = Files.size(mdPath);
            assertTrue(size > 0, "模块文档应有内容: " + mdFile);
            log.info("  {} 验证通过 ({} bytes)", mdFile, size);
        }

        log.info("所有模块文档验证通过");
    }
}
