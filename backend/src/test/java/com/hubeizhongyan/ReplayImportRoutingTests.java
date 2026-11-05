package com.hubeizhongyan;

import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.hubeizhongyan.module.imports.controller.ImportController;
import com.hubeizhongyan.module.imports.service.ImportDemoService;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockMultipartFile;
import static org.mockito.Mockito.*;

class ReplayImportRoutingTests {
    @Test void evaluationUploadNeverCallsProductionImport() {
        var service = mock(ImportDemoService.class);
        var file = new MockMultipartFile("file", "validation.xlsx", "application/octet-stream", new byte[]{1});
        when(service.uploadEvaluation(file)).thenReturn(JsonNodeFactory.instance.arrayNode());
        new ImportController(service).upload(null, "evaluation", file);
        verify(service).uploadEvaluation(file);
        verify(service, never()).upload(any(), any());
    }

    @Test void normalUploadKeepsExistingImportWorkflow() {
        var service = mock(ImportDemoService.class);
        var file = new MockMultipartFile("file", "training.xlsx", "application/octet-stream", new byte[]{1});
        new ImportController(service).upload(null, "analysis", file);
        verify(service).upload(null, file);
        verify(service, never()).uploadEvaluation(any());
    }
}
