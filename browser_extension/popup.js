/**
 * Smart Assist Extension Popup Script
 * 
 * Handles popup UI interactions and communication with content script.
 * Supports both recording and execution modes.
 * Now synchronizes with the Python server via REST endpoints.
 */

(function() {
    'use strict';

    // DOM Elements
    const startBtn = document.getElementById('startBtn');
    const stopBtn = document.getElementById('stopBtn');
    const clickModeBtn = document.getElementById('clickModeBtn');
    const inputModeBtn = document.getElementById('inputModeBtn');
    const statusPanel = document.getElementById('statusPanel');
    const statusValue = document.getElementById('statusValue');
    const connectionDot = document.getElementById('connectionDot');
    const connectionText = document.getElementById('connectionText');
    const assistantSelect = document.getElementById('assistantSelect');
    const executeBtn = document.getElementById('executeBtn');
    const assistantsSection = document.getElementById('assistantsSection');

    // Server URL
    const SERVER_URL = 'http://localhost:5000';

    // State (kept in sync with server)
    let isRecording = false;
    let currentMode = null;
    let assistants = [];

    /**
     * Initialize popup
     */
    function init() {
        // First sync with server
        syncPopupState();
        
        // Then set up periodic sync (every 2 seconds)
        setInterval(syncPopupState, 2000);
        
        // Event listeners
        startBtn.addEventListener('click', onStartClick);
        stopBtn.addEventListener('click', onStopClick);
        clickModeBtn.addEventListener('click', () => onModeClick('click'));
        inputModeBtn.addEventListener('click', () => onModeClick('input'));
        
        if (executeBtn) {
            executeBtn.addEventListener('click', onExecuteClick);
        }
    }

    /**
     * Sync popup state with server
     */
    async function syncPopupState() {
        try {
            const response = await fetch(`${SERVER_URL}/status`);
            if (!response.ok) {
                setConnectionStatus(false);
                return;
            }
            const data = await response.json();
            
            // Update local state
            isRecording = data.is_recording;
            currentMode = data.mode;
            
            setConnectionStatus(true);
            updateUI();
            
            // Also load assistants list if not loaded or changed
            loadAssistants();
            
        } catch (error) {
            console.warn('Failed to sync with server:', error);
            setConnectionStatus(false);
            // If server unreachable, force UI to idle
            isRecording = false;
            currentMode = null;
            updateUI();
        }
    }

    /**
     * Update connection status UI
     */
    function setConnectionStatus(connected) {
        if (connected) {
            connectionDot.className = 'connection-dot connected';
            connectionText.textContent = 'Connected to Smart Assist';
        } else {
            connectionDot.className = 'connection-dot disconnected';
            connectionText.textContent = 'Not connected - Start Smart Assist app';
        }
    }

    /**
     * Load available assistants
     * For now, we fetch from server if there's an endpoint; otherwise use placeholder.
     * In production, you'd have a /assistants endpoint.
     */
    async function loadAssistants() {
        // For demo, we'll keep the placeholder; but we could later add an endpoint.
        // This function is called periodically, so we avoid unnecessary DOM updates.
        if (assistantSelect && assistantSelect.options.length <= 1) {
            // Clear existing options except the first placeholder
            while (assistantSelect.options.length > 1) {
                assistantSelect.remove(1);
            }
            
            // In a real implementation, you'd fetch from `${SERVER_URL}/assistants`
            // For now, we'll leave it empty; the user can still type manually?
            // Better to show a message.
            const option = document.createElement('option');
            option.value = '';
            option.textContent = 'No assistants found';
            option.disabled = true;
            assistantSelect.appendChild(option);
        }
    }

    /**
     * Handle Start button click
     */
    async function onStartClick() {
        try {
            const response = await fetch(`${SERVER_URL}/start`, { method: 'POST' });
            if (!response.ok) {
                showError('Failed to start recording on server');
                return;
            }
            // Server state updated; sync will update UI shortly.
            // Also notify the content script (optional, but good for immediate feedback)
            const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
            await chrome.tabs.sendMessage(tab.id, { action: 'startRecording' }).catch(() => {});
        } catch (error) {
            console.error('Error starting recording:', error);
            showError('Could not start recording. Make sure Smart Assist is running.');
        }
    }

    /**
     * Handle Stop button click
     */
    async function onStopClick() {
        try {
            const response = await fetch(`${SERVER_URL}/stop`, { method: 'POST' });
            if (!response.ok) {
                showError('Failed to stop recording on server');
                return;
            }
            const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
            await chrome.tabs.sendMessage(tab.id, { action: 'stopRecording' }).catch(() => {});
        } catch (error) {
            console.error('Error stopping recording:', error);
        }
    }

    /**
     * Handle mode button click
     */
    async function onModeClick(mode) {
        if (!isRecording) {
            showError('Start recording first');
            return;
        }
        try {
            const response = await fetch(`${SERVER_URL}/mode/${mode}`, { method: 'POST' });
            if (!response.ok) {
                const err = await response.json();
                showError(err.error || 'Failed to set mode');
                return;
            }
            const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
            await chrome.tabs.sendMessage(tab.id, { action: 'setMode', mode: mode }).catch(() => {});
        } catch (error) {
            console.error('Error setting mode:', error);
            showError('Failed to set mode');
        }
    }

    /**
     * Handle execute button click
     */
    async function onExecuteClick() {
        if (!assistantSelect || !assistantSelect.value) {
            showError('Please select an assistant');
            return;
        }
        
        const assistantName = assistantSelect.value;
        
        try {
            const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
            
            // Send execution command to content script
            await chrome.tabs.sendMessage(tab.id, { 
                action: 'executeWorkflow', 
                assistant: assistantName,
                inputValues: {} // In a real implementation, you'd collect input values
            });
            
            statusValue.textContent = `Executing ${assistantName}...`;
            
        } catch (error) {
            console.error('Error executing workflow:', error);
            showError('Failed to execute workflow');
        }
    }

    /**
     * Update UI based on current state
     */
    function updateUI() {
        // Update status panel
        if (isRecording) {
            statusPanel.className = 'status recording';
            statusValue.textContent = currentMode 
                ? `Recording (${currentMode.toUpperCase()} mode)` 
                : 'Recording (select mode)';
            
            startBtn.disabled = true;
            stopBtn.disabled = false;
            clickModeBtn.disabled = false;
            inputModeBtn.disabled = false;
            
            // Hide execution section during recording
            if (assistantsSection) {
                assistantsSection.style.display = 'none';
            }
        } else {
            statusPanel.className = 'status idle';
            statusValue.textContent = 'Idle';
            
            startBtn.disabled = false;
            stopBtn.disabled = true;
            clickModeBtn.disabled = true;
            inputModeBtn.disabled = true;
            
            // Show execution section when idle
            if (assistantsSection) {
                assistantsSection.style.display = 'block';
            }
        }
        
        // Update mode buttons
        clickModeBtn.className = currentMode === 'click' ? 'mode-btn active' : 'mode-btn';
        inputModeBtn.className = currentMode === 'input' ? 'mode-btn active' : 'mode-btn';
    }

    /**
     * Show error message
     */
    function showError(message) {
        statusValue.textContent = message;
        statusValue.style.color = '#e81123';
        
        setTimeout(() => {
            statusValue.style.color = '';
            updateUI();
        }, 3000);
    }

    // Initialize
    document.addEventListener('DOMContentLoaded', init);
})();